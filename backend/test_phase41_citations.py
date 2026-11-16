"""
Phase 4, Task 1: Unit Tests for Citation Precision and Claim-Level Grounding.

Tests:
1. Correctly cited supported claim -> Verified, PASS, 100% grounded.
2. Factual claim with no citation -> Detected and flagged as missing citation.
3. Citation pointing to an unrelated passage -> Detected and flagged as unsupported cited claim.
4. Invalid citation index (e.g. [99]) -> Detected as out-of-range index.
5. Response containing both supported and unsupported claims -> Safely prunes unsupported claim,
   retains verified claim in final answer, documents pruning in resolution basis.
6. Valid answer with multiple citations -> Preserves multiple valid citations, RESOLVED outcome.
"""

import sys
from pathlib import Path
from typing import Dict, Any, List

# Ensure backend directory is in sys.path
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.citation_validator import (
    audit_citations_and_claims,
    extract_claims_from_draft,
    verify_claim_grounding,
)
from app.agents.critic_agent import CriticAgent
from app.agents.arbitration_agent import ArbitrationAgent


PASSAGES = [
    {
        "passage_id": "doc1_p1",
        "saved_filename": "sec_policy_2024.txt",
        "text": "All corporate workstations and laptops must enforce AES-256 bit encryption standard across all local disks.",
        "metadata": {
            "filename": "sec_policy_2024.txt",
            "document_title": "Corporate Information Security Policy 2024",
            "effective_date": "2024-01-15",
        },
    },
    {
        "passage_id": "doc2_p1",
        "saved_filename": "travel_rules_2023.txt",
        "text": "Central government officials in Pay Level 14 are entitled to travel by Vande Bharat Express in Executive Class on official tour.",
        "metadata": {
            "filename": "travel_rules_2023.txt",
            "document_title": "Official Travel Entitlement Order 2023",
            "effective_date": "2023-10-04",
        },
    },
]

CITATIONS = [
    {
        "citation_id": 1,
        "filename": "sec_policy_2024.txt",
        "saved_filename": "sec_policy_2024.txt",
        "document_title": "Corporate Information Security Policy 2024",
        "passage_id": "doc1_p1",
        "effective_or_issue_date": "2024-01-15",
        "quoted_snippet": "All corporate workstations and laptops must enforce AES-256 bit encryption standard across all local disks.",
    },
    {
        "citation_id": 2,
        "filename": "travel_rules_2023.txt",
        "saved_filename": "travel_rules_2023.txt",
        "document_title": "Official Travel Entitlement Order 2023",
        "passage_id": "doc2_p1",
        "effective_or_issue_date": "2023-10-04",
        "quoted_snippet": "Central government officials in Pay Level 14 are entitled to travel by Vande Bharat Express in Executive Class on official tour.",
    },
]


def test_1_correctly_cited_supported_claim():
    """Case 1: A factual claim citing [1] where passage [1] directly substantiates the claim."""
    draft = (
        "Based on Corporate Information Security Policy 2024 (dated 2024-01-15):\n"
        "• All corporate workstations and laptops must enforce AES-256 bit encryption [1]"
    )
    audit = audit_citations_and_claims(draft, PASSAGES, CITATIONS)
    assert audit.is_completely_grounded is True, "Expected claim to be completely grounded"
    assert len(audit.issues) == 0, f"Expected 0 issues, got {audit.issues}"
    assert len(audit.supported_claims) == 1, "Expected 1 supported claim"
    assert audit.supported_claims[0].supporting_citations == [1]
    print("  [PASS] Test 1: Correctly cited supported claim verified successfully.")


def test_2_factual_claim_with_no_citation():
    """Case 2: A substantive factual claim with no [N] citation marker."""
    draft = (
        "Based on Corporate Information Security Policy 2024:\n"
        "• All corporate workstations must enforce AES-256 bit encryption"
    )
    audit = audit_citations_and_claims(draft, PASSAGES, CITATIONS)
    assert audit.is_completely_grounded is False, "Expected ungrounded audit due to missing citation"
    assert any("citation" in i.get("issue_type", "").lower() for i in audit.issues), (
        f"Expected missing citation issue, got: {audit.issues}"
    )
    assert len(audit.uncited_factual_claims) == 1, "Expected 1 uncited factual claim"
    print("  [PASS] Test 2: Factual claim with no citation correctly caught and flagged.")


def test_3_citation_pointing_to_unrelated_passage():
    """Case 3: A claim asserting encryption rules citing passage [2] (which is about train travel)."""
    draft = (
        "Based on Corporate Information Security Policy 2024:\n"
        "• All corporate workstations must enforce AES-256 bit encryption [2]"
    )
    audit = audit_citations_and_claims(draft, PASSAGES, CITATIONS)
    assert audit.is_completely_grounded is False, "Expected failure due to unrelated passage citation"
    assert any(i.get("issue_type") == "unsupported_cited_claim" for i in audit.issues), (
        f"Expected unsupported_cited_claim issue, got: {audit.issues}"
    )
    assert len(audit.unsupported_claims) == 1, "Expected 1 unsupported claim"
    print("  [PASS] Test 3: Citation pointing to an unrelated passage correctly flagged.")


def test_4_invalid_citation_index():
    """Case 4: A claim citing [99] when only 2 citations/passages exist."""
    draft = (
        "Based on Corporate Information Security Policy 2024:\n"
        "• All corporate workstations must enforce AES-256 bit encryption [99]"
    )
    audit = audit_citations_and_claims(draft, PASSAGES, CITATIONS)
    assert audit.is_completely_grounded is False, "Expected failure due to out-of-range index"
    assert any(
        i.get("issue_type") == "missing_or_incorrect_citation" and "99" in str(i.get("evidence", ""))
        for i in audit.issues
    ), f"Expected invalid citation index [99] issue, got: {audit.issues}"
    assert len(audit.invalid_index_claims) == 1, "Expected 1 invalid index claim"
    print("  [PASS] Test 4: Invalid citation index [99] correctly caught and rejected.")


def test_5_response_with_mixed_supported_and_unsupported_claims():
    """Case 5: A draft with 1 supported claim and 1 unsupported claim."""
    draft = (
        "Based on Corporate Policies:\n"
        "• All corporate workstations and laptops must enforce AES-256 bit encryption [1]\n"
        "• All employees receive a $500 monthly personal travel stipend [2]"
    )
    audit = audit_citations_and_claims(draft, PASSAGES, CITATIONS)
    assert audit.has_pruned_claims is True, "Expected audit to signal pruned claims"
    assert len(audit.supported_claims) == 1, "Expected 1 supported claim"
    assert len(audit.unsupported_claims) == 1, "Expected 1 unsupported claim"

    # Verify that the pruned draft answer preserves the supported claim and drops the unsupported one
    assert "AES-256 bit encryption [1]" in audit.pruned_draft_answer, "Supported claim must remain"
    assert "$500 monthly personal travel stipend" not in audit.pruned_draft_answer, (
        "Unsupported claim must be pruned"
    )
    print("  [PASS] Test 5: Mixed response safely pruned unsupported claim while preserving verified claim.")


def test_6_valid_answer_with_multiple_citations():
    """Case 6: A valid answer containing multiple distinct verified citations."""
    draft = (
        "Based on Official Policies:\n"
        "• Workstations must use AES-256 bit encryption across all local disks [1]\n"
        "• Officials in Pay Level 14 are entitled to Executive Class on Vande Bharat Express [2]"
    )
    audit = audit_citations_and_claims(draft, PASSAGES, CITATIONS)
    assert audit.is_completely_grounded is True, "Expected answer to be completely grounded"
    assert len(audit.issues) == 0, f"Expected 0 issues for valid multi-citation answer, got {audit.issues}"
    assert len(audit.supported_claims) == 2, "Expected 2 supported claims"
    assert audit.has_pruned_claims is False, "No claims should be pruned"
    assert "AES-256" in audit.pruned_draft_answer and "Vande Bharat" in audit.pruned_draft_answer
    print("  [PASS] Test 6: Valid answer with multiple citations successfully verified.")


def test_7_arbitrator_mixed_claims_pruning_e2e():
    """Case 7: Verify ArbitrationAgent prunes unsupported claim and preserves supported claim in final_answer."""
    arbitrator = ArbitrationAgent()
    state = {
        "question": "What encryption standard is required?",
        "draft_answer": (
            "Based on Corporate Information Security Policy 2024:\n"
            "• All corporate workstations and laptops must enforce AES-256 bit encryption standard [1]\n"
            "• Employees receive a $500 monthly personal travel stipend [2]"
        ),
        "citations": CITATIONS,
        "retrieved_passages": PASSAGES,
        "is_sufficiently_supported": True,
        "critic_status": "FLAG",
        "critic_issues": [{
            "issue_type": "unsupported_cited_claim",
            "description": "Travel stipend claim is unsupported",
            "severity": "HIGH",
        }],
    }
    result = arbitrator._arbitrate_node(state)
    assert result["outcome"] == "RESOLVED", f"Expected RESOLVED, got {result['outcome']}"
    assert "AES-256" in result["final_answer"], "Supported claim must remain in final_answer"
    assert "$500" not in result["final_answer"], "Unsupported claim must be pruned from final_answer"
    assert "retained 1 verified claim" in result["resolution_basis"].lower(), (
        f"Expected pruning basis, got: {result['resolution_basis']}"
    )
    print("  [PASS] Test 7: Arbitrator mixed claims pruning end-to-end passed.")


def test_8_arbitrator_all_unsupported_abstain_e2e():
    """Case 8: Verify ArbitrationAgent safely ABSTAINS when all draft claims are ungrounded."""
    arbitrator = ArbitrationAgent()
    state = {
        "question": "What encryption standard is required?",
        "draft_answer": (
            "Based on Corporate Policies:\n"
            "• Employees receive a $500 monthly personal travel stipend [2]\n"
            "• Subsidized lunch is provided in the cafeteria [99]"
        ),
        "citations": CITATIONS,
        "retrieved_passages": PASSAGES,
        "is_sufficiently_supported": True,
        "critic_status": "FLAG",
        "critic_issues": [{
            "issue_type": "unsupported_cited_claim",
            "severity": "HIGH",
        }],
    }
    result = arbitrator._arbitrate_node(state)
    assert result["outcome"] == "ABSTAIN", f"Expected ABSTAIN, got {result['outcome']}"
    assert result["final_answer"] == "", f"Expected empty final answer on abstention, got {result['final_answer']}"
    assert "citation validation" in result["abstention_reason"].lower(), (
        f"Expected citation validation in abstention_reason, got {result['abstention_reason']}"
    )
    print("  [PASS] Test 8: Arbitrator all-unsupported abstention end-to-end passed.")


def run_all_tests():
    print("=" * 75)
    print(" Running Phase 4, Task 1 Citation Precision Unit Tests")
    print("=" * 75)
    test_1_correctly_cited_supported_claim()
    test_2_factual_claim_with_no_citation()
    test_3_citation_pointing_to_unrelated_passage()
    test_4_invalid_citation_index()
    test_5_response_with_mixed_supported_and_unsupported_claims()
    test_6_valid_answer_with_multiple_citations()
    test_7_arbitrator_mixed_claims_pruning_e2e()
    test_8_arbitrator_all_unsupported_abstain_e2e()
    print("=" * 75)
    print(" ALL 8 PHASE 4.1 UNIT TESTS PASSED SUCCESSFULLY!")
    print("=" * 75)


if __name__ == "__main__":
    run_all_tests()
