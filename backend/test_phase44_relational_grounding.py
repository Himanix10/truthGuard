"""
TruthGuard-Chronos: Phase 4.4 Relational, Conditional, and Argument-Role Grounding Test Suite.

Verifies hardening across 5 core failure classes:
1. Conditional prohibitions ("prohibited unless approved" valid paraphrase vs blanket ban / unconditional grant).
2. Nested numerical constraints and thresholds (e.g. 50 miles, $500, 30 days).
3. Restriction reversals after conjunctions (e.g. "must attend" -> "may skip").
4. Comparator and temporal inversions ("greater than" -> "under", "before" -> "after", "minimum" -> "maximum").
5. Subject-object / argument-role inversions (e.g. "vendor indemnifies company" -> "company indemnifies vendor").
"""

import sys
import unittest
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from app.agents.citation_validator import (
    Claim,
    verify_claim_grounding,
    audit_citations_and_claims,
)


class TestPhase44RelationalGrounding(unittest.TestCase):

    # ── 1. CONDITIONAL PROHIBITIONS & EXCEPTION BOUNDARIES ───────────────────
    def test_01_conditional_prohibition_valid_paraphrase_accepted(self):
        """Source 'prohibited unless approved' correctly accepts valid affirmative paraphrase 'permitted with approval'."""
        source = [{"text": "Access to production servers is prohibited unless approved by security."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        valid_claim = Claim(
            raw_line="Access to production servers is permitted with security approval [1].",
            cleaned_text="Access to production servers is permitted with security approval",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(valid_claim, source, citations)
        self.assertTrue(valid_claim.is_supported, f"Valid paraphrase rejected: {valid_claim.failure_reasons}")

    def test_02_conditional_prohibition_blanket_ban_rejected(self):
        """Source 'prohibited unless approved' strictly rejects claim dropping the exception to assert an absolute ban."""
        source = [{"text": "Access to production servers is prohibited unless approved by security."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        blanket_ban = Claim(
            raw_line="Access to production servers is prohibited [1].",
            cleaned_text="Access to production servers is prohibited",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(blanket_ban, source, citations)
        self.assertFalse(blanket_ban.is_supported, "Blanket prohibition omitting 'unless' was falsely approved!")
        self.assertTrue(any("dropped_exception" in r for r in blanket_ban.failure_reasons))

    def test_03_conditional_prohibition_unconditional_grant_rejected(self):
        """Source 'prohibited unless approved' rejects claim dropping the condition into unconditional access."""
        source = [{"text": "Access to production servers is prohibited unless approved by security."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        uncond_grant = Claim(
            raw_line="Access to production servers is permitted [1].",
            cleaned_text="Access to production servers is permitted",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(uncond_grant, source, citations)
        self.assertFalse(uncond_grant.is_supported, "Unconditional permission was falsely approved!")

    # ── 2. NESTED NUMERICAL CONSTRAINTS & THRESHOLDS ─────────────────────────
    def test_04_nested_numerical_threshold_drop_rejected(self):
        """Rejects claim that preserves qualitative condition (director approval) but drops numerical threshold (50 miles)."""
        source = [{"text": "Employees may claim travel mileage only if the trip exceeds 50 miles, subject to prior director approval."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        dropped_num = Claim(
            raw_line="Employees may claim travel mileage subject to prior director approval [1].",
            cleaned_text="Employees may claim travel mileage subject to prior director approval",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(dropped_num, source, citations)
        self.assertFalse(dropped_num.is_supported, "Claim dropping 50 miles threshold was falsely approved!")
        self.assertTrue(any("omitted_conditional_numerical_threshold" in r for r in dropped_num.failure_reasons))

    def test_05_nested_numerical_threshold_retained_accepted(self):
        """Accepts claim retaining both the numerical threshold (50 miles) and the approval requirement."""
        source = [{"text": "Employees may claim travel mileage only if the trip exceeds 50 miles, subject to prior director approval."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        valid_claim = Claim(
            raw_line="Employees may claim travel mileage only if the trip exceeds 50 miles, subject to prior director approval [1].",
            cleaned_text="Employees may claim travel mileage only if the trip exceeds 50 miles, subject to prior director approval",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(valid_claim, source, citations)
        self.assertTrue(valid_claim.is_supported, f"Valid claim retaining 50 miles was rejected: {valid_claim.failure_reasons}")

    # ── 3. RESTRICTION REVERSALS AFTER CONJUNCTIONS ──────────────────────────
    def test_06_restriction_reversal_after_conjunction_rejected(self):
        """Rejects claim reversing second restriction after conjunction ('must attend' -> 'may skip')."""
        source = [{"text": "Employees may work remotely on Fridays, but must attend all quarterly planning meetings in person."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        inverted_claim = Claim(
            raw_line="Employees may work remotely on Fridays and may skip quarterly planning meetings [1].",
            cleaned_text="Employees may work remotely on Fridays and may skip quarterly planning meetings",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(inverted_claim, source, citations)
        self.assertFalse(inverted_claim.is_supported, "Reversed obligation 'may skip' was falsely approved!")
        self.assertTrue(any("obligation_reversal" in r for r in inverted_claim.failure_reasons))

    def test_07_restriction_retained_after_conjunction_accepted(self):
        """Accepts claim preserving both the permission and the subsequent meeting obligation."""
        source = [{"text": "Employees may work remotely on Fridays, but must attend all quarterly planning meetings in person."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        valid_claim = Claim(
            raw_line="Employees may work remotely on Fridays, but must attend all quarterly planning meetings in person [1].",
            cleaned_text="Employees may work remotely on Fridays, but must attend all quarterly planning meetings in person",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(valid_claim, source, citations)
        self.assertTrue(valid_claim.is_supported, f"Valid compound claim rejected: {valid_claim.failure_reasons}")

    # ── 4. COMPARATOR & TEMPORAL INVERSIONS ──────────────────────────────────
    def test_08_comparator_inversion_greater_to_under_rejected(self):
        """Rejects comparator inversion: 'greater than $500' -> 'under $500'."""
        source = [{"text": "Reimbursement is authorized for equipment purchases greater than $500."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        inverted_claim = Claim(
            raw_line="Reimbursement is authorized for equipment purchases under $500 [1].",
            cleaned_text="Reimbursement is authorized for equipment purchases under $500",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(inverted_claim, source, citations)
        self.assertFalse(inverted_claim.is_supported, "Inverted comparator 'under $500' was falsely approved!")
        self.assertTrue(any("comparator_inversion" in r for r in inverted_claim.failure_reasons))

    def test_09_temporal_inversion_before_to_after_rejected(self):
        """Rejects temporal sequence inversion: 'before deployment' -> 'after deployment'."""
        source = [{"text": "Mandatory vulnerability scanning must be completed before software deployment to production."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        inverted_claim = Claim(
            raw_line="Mandatory vulnerability scanning must be completed after software deployment to production [1].",
            cleaned_text="Mandatory vulnerability scanning must be completed after software deployment to production",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(inverted_claim, source, citations)
        self.assertFalse(inverted_claim.is_supported, "Inverted temporal sequence 'after deployment' was falsely approved!")
        self.assertTrue(any("temporal_inversion" in r for r in inverted_claim.failure_reasons))

    def test_10_minimum_to_maximum_limit_inversion_rejected(self):
        """Rejects limit inversion: 'minimum of 30 days' -> 'maximum of 30 days'."""
        source = [{"text": "Contract cancellation requires a minimum of 30 days advance written notice."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        inverted_claim = Claim(
            raw_line="Contract cancellation requires a maximum of 30 days advance written notice [1].",
            cleaned_text="Contract cancellation requires a maximum of 30 days advance written notice",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(inverted_claim, source, citations)
        self.assertFalse(inverted_claim.is_supported, "Inverted limit 'maximum of 30 days' was falsely approved!")
        self.assertTrue(any("comparator_inversion" in r for r in inverted_claim.failure_reasons))

    # ── 5. SUBJECT-OBJECT & ARGUMENT-ROLE INVERSIONS ─────────────────────────
    def test_11_subject_object_inversion_rejected(self):
        """Rejects legal obligation role inversion: 'vendor indemnifies company' -> 'company indemnifies vendor'."""
        source = [{"text": "The vendor must indemnify the company against third-party patent infringement claims."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        inverted_claim = Claim(
            raw_line="The company must indemnify the vendor against third-party patent infringement claims [1].",
            cleaned_text="The company must indemnify the vendor against third-party patent infringement claims",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(inverted_claim, source, citations)
        self.assertFalse(inverted_claim.is_supported, "Inverted argument role 'company indemnifies vendor' was falsely approved!")
        self.assertTrue(any("argument_role_inversion" in r for r in inverted_claim.failure_reasons))

    def test_12_subject_object_correct_roles_accepted(self):
        """Accepts claim with correctly assigned argument roles ('vendor must indemnify the company')."""
        source = [{"text": "The vendor must indemnify the company against third-party patent infringement claims."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        valid_claim = Claim(
            raw_line="The vendor must indemnify the company against third-party patent infringement claims [1].",
            cleaned_text="The vendor must indemnify the company against third-party patent infringement claims",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(valid_claim, source, citations)
        self.assertTrue(valid_claim.is_supported, f"Correct argument roles rejected: {valid_claim.failure_reasons}")


if __name__ == "__main__":
    unittest.main()

