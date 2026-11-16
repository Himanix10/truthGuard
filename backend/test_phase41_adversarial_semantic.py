"""
Phase 4, Task 2: Adversarial Semantic Grounding Test Suite.

Probes the citation validator and arbitration agent for semantic grounding hardening:
1. Negation reversal -> REJECTED.
2. Exception reversal -> REJECTED.
3. Conditionality loss -> REJECTED.
4. Numeric, date, and month mismatch -> REJECTED.
5. Entity substitution -> REJECTED.
6. Mixed supported and unsupported claims -> Safely pruned without corruption.
7. Multi-passage compound claims -> REJECTED if any material clause is ungrounded.
8. Valid affirmative, negative, qualified, and multi-citation claims -> ACCEPTED.
"""

import sys
from pathlib import Path
from typing import Dict, Any, List

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.citation_validator import (
    audit_citations_and_claims,
    extract_claims_from_draft,
    verify_claim_grounding,
)
from app.agents.arbitration_agent import ArbitrationAgent


def test_case_1_negation_reversal():
    """Case 1: Negation Reversal must be REJECTED."""
    passages = [{
        "passage_id": "p1",
        "text": "The policy does not permit reimbursement for personal travel under any circumstances.",
        "metadata": {"filename": "travel_policy.txt", "document_title": "Corporate Travel Policy"},
    }]
    citations = [{
        "citation_id": 1,
        "filename": "travel_policy.txt",
        "quoted_snippet": "The policy does not permit reimbursement for personal travel under any circumstances.",
    }]
    draft = "Based on Corporate Travel Policy:\n• The policy permits reimbursement for personal travel [1]"
    audit = audit_citations_and_claims(draft, passages, citations)

    claim = [c for c in audit.claims if c.is_factual][0]
    assert claim.is_supported is False, f"Expected negation reversal to be REJECTED, but was approved!"
    assert any("polarity_reversal" in r for r in claim.failure_reasons), f"Expected polarity reversal reason, got {claim.failure_reasons}"
    assert len(audit.unsupported_claims) == 1
    print("  [PASS] Case 1: Negation reversal successfully detected and rejected.")


def test_case_2_exception_reversal():
    """Case 2: Exception Reversal must be REJECTED."""
    passages = [{
        "passage_id": "p1",
        "text": "Employees may work remotely, except during mandatory onsite training sessions.",
        "metadata": {"filename": "remote_work.txt", "document_title": "Remote Work Policy"},
    }]
    citations = [{
        "citation_id": 1,
        "filename": "remote_work.txt",
        "quoted_snippet": "Employees may work remotely, except during mandatory onsite training sessions.",
    }]
    draft = "Based on Remote Work Policy:\n• Employees may work remotely during mandatory onsite training [1]"
    audit = audit_citations_and_claims(draft, passages, citations)

    claim = [c for c in audit.claims if c.is_factual][0]
    assert claim.is_supported is False, f"Expected exception reversal to be REJECTED, but was approved!"
    assert any("exception_reversal" in r for r in claim.failure_reasons), f"Expected exception_reversal reason, got {claim.failure_reasons}"
    print("  [PASS] Case 2: Exception reversal successfully detected and rejected.")


def test_case_3_conditionality_loss():
    """Case 3: Conditionality Loss must be REJECTED."""
    passages = [{
        "passage_id": "p1",
        "text": "Reimbursement is allowed only with prior written approval from the department head.",
        "metadata": {"filename": "finance_policy.txt", "document_title": "Finance Approvals"},
    }]
    citations = [{
        "citation_id": 1,
        "filename": "finance_policy.txt",
        "quoted_snippet": "Reimbursement is allowed only with prior written approval from the department head.",
    }]
    draft = "Based on Finance Approvals:\n• Reimbursement is allowed [1]"
    audit = audit_citations_and_claims(draft, passages, citations)

    claim = [c for c in audit.claims if c.is_factual][0]
    assert claim.is_supported is False, f"Expected conditionality loss to be REJECTED, but was approved!"
    assert any("conditionality_loss" in r for r in claim.failure_reasons), f"Expected conditionality_loss reason, got {claim.failure_reasons}"
    print("  [PASS] Case 3: Conditionality loss successfully detected and rejected.")


def test_case_4_numeric_and_date_mismatch():
    """Case 4: Numeric, Date Year, and Month Text Mismatches must all be REJECTED."""
    passages = [{
        "passage_id": "p1",
        "text": "Maximum per diem reimbursement is $50, effective 2024-01-15 for all domestic travel.",
        "metadata": {"filename": "travel_2024.txt", "document_title": "Travel Memo 2024"},
    }]
    citations = [{
        "citation_id": 1,
        "filename": "travel_2024.txt",
        "quoted_snippet": "Maximum per diem reimbursement is $50, effective 2024-01-15 for all domestic travel.",
    }]

    # 4A: Amount mismatch ($100 vs $50)
    draft_a = "Based on Travel Memo 2024:\n• Maximum per diem reimbursement is $100 [1]"
    audit_a = audit_citations_and_claims(draft_a, passages, citations)
    claim_a = [c for c in audit_a.claims if c.is_factual][0]
    assert claim_a.is_supported is False, "Expected $100 amount mismatch to be REJECTED"

    # 4B: Year mismatch (2025 vs 2024)
    draft_b = "Based on Travel Memo 2024:\n• Maximum per diem reimbursement is $50, effective 2025-01-15 [1]"
    audit_b = audit_citations_and_claims(draft_b, passages, citations)
    claim_b = [c for c in audit_b.claims if c.is_factual][0]
    assert claim_b.is_supported is False, "Expected 2025 year mismatch to be REJECTED"

    # 4C: Month textual mismatch (October vs January/01)
    draft_c = "Based on Travel Memo 2024:\n• Maximum per diem reimbursement is $50, effective October 15, 2024 [1]"
    audit_c = audit_citations_and_claims(draft_c, passages, citations)
    claim_c = [c for c in audit_c.claims if c.is_factual][0]
    assert claim_c.is_supported is False, "Expected October month mismatch to be REJECTED"

    print("  [PASS] Case 4: Numeric, year, and month mismatches all successfully detected and rejected.")


def test_case_5_entity_substitution():
    """Case 5: Entity Substitution (e.g. Human Resources vs Department of Finance) must be REJECTED."""
    passages = [{
        "passage_id": "p1",
        "text": "Department of Finance requires dual authorization for all wire transfers exceeding $5,000.",
        "metadata": {"filename": "finance_controls.txt", "document_title": "Internal Controls Policy"},
    }]
    citations = [{
        "citation_id": 1,
        "filename": "finance_controls.txt",
        "quoted_snippet": "Department of Finance requires dual authorization for all wire transfers exceeding $5,000.",
    }]
    draft = "Based on Internal Controls Policy:\n• Human Resources requires dual authorization for all wire transfers [1]"
    audit = audit_citations_and_claims(draft, passages, citations)

    claim = [c for c in audit.claims if c.is_factual][0]
    assert claim.is_supported is False, "Expected Human Resources entity substitution to be REJECTED!"
    assert any("unmatched_entities" in r for r in claim.failure_reasons), f"Expected unmatched_entities, got {claim.failure_reasons}"
    print("  [PASS] Case 5: Entity substitution successfully detected and rejected.")


def test_case_6_mixed_claims_safe_pruning():
    """Case 6: Pruning integrity removes ungrounded claims cleanly without corrupting supported claims."""
    passages = [
        {
            "passage_id": "p1",
            "text": "All employee workstations must use AES-256 bit disk encryption.",
            "metadata": {"filename": "sec_policy.txt", "document_title": "Security Policy 2024"},
        },
        {
            "passage_id": "p2",
            "text": "Travel per diem for official domestic trips is $50.",
            "metadata": {"filename": "travel_memo.txt", "document_title": "Travel Memo"},
        },
    ]
    citations = [
        {"citation_id": 1, "filename": "sec_policy.txt", "quoted_snippet": "All employee workstations must use AES-256 bit disk encryption."},
        {"citation_id": 2, "filename": "travel_memo.txt", "quoted_snippet": "Travel per diem for official domestic trips is $50."},
    ]

    draft = (
        "Based on Corporate Policies:\n"
        "• All employee workstations must use AES-256 bit disk encryption [1]\n"
        "• Travel per diem for official domestic trips is $500 [2]"
    )

    arbitrator = ArbitrationAgent()
    state = {
        "question": "What are the workstation encryption and travel per diem rates?",
        "draft_answer": draft,
        "citations": citations,
        "retrieved_passages": passages,
        "is_sufficiently_supported": True,
        "critic_status": "FLAG",
        "critic_issues": [{
            "issue_type": "unsupported_cited_claim",
            "description": "Travel per diem amount $500 is not supported by passage 2 ($50)",
            "severity": "HIGH",
        }],
    }
    res = arbitrator._arbitrate_node(state)
    assert res["outcome"] == "RESOLVED"
    assert "AES-256 bit disk encryption [1]" in res["final_answer"], "Supported claim must remain"
    assert "$500" not in res["final_answer"], "Unsupported claim must be pruned"
    assert "retained 1 verified claim" in res["resolution_basis"].lower()
    print("  [PASS] Case 6: Mixed supported/unsupported claims safely pruned without corruption.")


def test_case_7_multi_passage_compound_grounding():
    """Case 7: Multi-passage compound claims must be REJECTED if any material clause is ungrounded."""
    passages = [
        {"passage_id": "p1", "text": "Policy A sets base salary at $50,000 per annum for all software engineers.", "metadata": {"filename": "pol_a.txt"}},
        {"passage_id": "p2", "text": "Policy B provides standard health insurance coverage to all permanent staff.", "metadata": {"filename": "pol_b.txt"}},
    ]
    citations = [
        {"citation_id": 1, "filename": "pol_a.txt", "quoted_snippet": "Policy A sets base salary at $50,000 per annum for all software engineers."},
        {"citation_id": 2, "filename": "pol_b.txt", "quoted_snippet": "Policy B provides standard health insurance coverage to all permanent staff."},
    ]

    draft = "Based on Employment Policies:\n• Policy A sets base salary at $50,000 [1] and Policy B provides free company housing [2]"
    audit = audit_citations_and_claims(draft, passages, citations)

    claim = [c for c in audit.claims if c.is_factual][0]
    assert claim.is_supported is False, "Expected compound claim with ungrounded clause to be REJECTED!"
    assert any("unsupported_cited_claim" in r or "unsupported_compound_clause" in r for r in claim.failure_reasons)
    print("  [PASS] Case 7: Multi-passage compound claim with ungrounded clause successfully rejected.")


def test_case_8_valid_supported_claims_remain_accepted():
    """Case 8: Valid affirmative, negative, qualified, and multi-citation claims remain ACCEPTED."""
    passages = [
        {"passage_id": "p1", "text": "The policy strictly prohibits reimbursement for personal travel.", "metadata": {"filename": "doc1.txt"}},
        {"passage_id": "p2", "text": "Reimbursement is allowed only with prior written approval from the department head.", "metadata": {"filename": "doc2.txt"}},
        {"passage_id": "p3", "text": "All employee workstations must use AES-256 bit disk encryption standard.", "metadata": {"filename": "doc3.txt"}},
        {"passage_id": "p4", "text": "Officials in Pay Level 14 are entitled to Executive Class on Vande Bharat Express.", "metadata": {"filename": "doc4.txt"}},
    ]
    citations = [
        {"citation_id": 1, "filename": "doc1.txt", "quoted_snippet": "The policy strictly prohibits reimbursement for personal travel."},
        {"citation_id": 2, "filename": "doc2.txt", "quoted_snippet": "Reimbursement is allowed only with prior written approval from the department head."},
        {"citation_id": 3, "filename": "doc3.txt", "quoted_snippet": "All employee workstations must use AES-256 bit disk encryption standard."},
        {"citation_id": 4, "filename": "doc4.txt", "quoted_snippet": "Officials in Pay Level 14 are entitled to Executive Class on Vande Bharat Express."},
    ]

    # Sub-test 8A: Valid negative claim
    draft_neg = "Based on Travel Rules:\n• The policy prohibits reimbursement for personal travel [1]"
    audit_neg = audit_citations_and_claims(draft_neg, passages, citations)
    claim_neg = [c for c in audit_neg.claims if c.is_factual][0]
    assert claim_neg.is_supported is True, f"Valid negative claim should be ACCEPTED, got {claim_neg.failure_reasons}"

    # Sub-test 8B: Valid qualified claim preserving condition
    draft_cond = "Based on Approvals:\n• Reimbursement is allowed only with prior written approval [2]"
    audit_cond = audit_citations_and_claims(draft_cond, passages, citations)
    claim_cond = [c for c in audit_cond.claims if c.is_factual][0]
    assert claim_cond.is_supported is True, f"Valid qualified claim should be ACCEPTED, got {claim_cond.failure_reasons}"

    # Sub-test 8C: Valid compound multi-citation claim where both clauses are supported
    draft_comp = (
        "Based on Standards:\n"
        "• Workstations must use AES-256 bit disk encryption standard [3] and Level 14 officials travel in Executive Class [4]"
    )
    audit_comp = audit_citations_and_claims(draft_comp, passages, citations)
    claim_comp = [c for c in audit_comp.claims if c.is_factual][0]
    assert claim_comp.is_supported is True, f"Valid compound claim should be ACCEPTED, got {claim_comp.failure_reasons}"

    print("  [PASS] Case 8: Valid negative, qualified, and compound multi-citation claims all remain accepted.")


def run_all_tests():
    print("=" * 80)
    print(" TRUTHGUARD-CHRONOS: PHASE 4.2 ADVERSARIAL SEMANTIC GROUNDING VERIFICATION")
    print("=" * 80)
    test_case_1_negation_reversal()
    test_case_2_exception_reversal()
    test_case_3_conditionality_loss()
    test_case_4_numeric_and_date_mismatch()
    test_case_5_entity_substitution()
    test_case_6_mixed_claims_safe_pruning()
    test_case_7_multi_passage_compound_grounding()
    test_case_8_valid_supported_claims_remain_accepted()
    print("=" * 80)
    print(" ALL 8 ADVERSARIAL & POSITIVE VERIFICATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    run_all_tests()
