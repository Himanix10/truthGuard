"""
TruthGuard-Chronos: Phase 4.3 Scope, Attribution, and Hardening Test Suite.

Verifies fixes for the 5 confirmed defects from Phase 4.2 adversarial audit:
1. Modal 'may' false-positive vs Calendar Month 'May'.
2. Double-negative polarity inversion and valid affirmative paraphrases.
3. Single-word entity and geographic substitution (e.g. Maharashtra vs Gujarat, Oracle vs AWS).
4. Conditionality marker coverage ('contingent upon', 'contingent on', etc.).
5. Multi-citation clause attribution and swapped-citation rejection.
6. Negation scope preservation across coordinate conjunctions.
7. Safe bullet-level pruning of mixed supported/unsupported claims.
"""

import sys
import unittest
from pathlib import Path

# Ensure backend root is in sys.path
CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from app.agents.citation_validator import (
    Claim,
    verify_claim_grounding,
    audit_citations_and_claims,
    _extract_numbers_and_entities,
    _split_into_clauses,
    _analyze_predicate_polarity,
)


class TestPhase43ScopeAttribution(unittest.TestCase):

    # ── 1. MODAL "MAY" VS CALENDAR MONTH "MAY" ────────────────────────────────
    def test_01_modal_may_not_interpreted_as_month_five(self):
        """Verifies modal verb 'may' does NOT trigger an artificial month:5 entity requirement."""
        text = "Employees may access corporate email on personal mobile devices."
        entities = _extract_numbers_and_entities(text)
        self.assertNotIn("month:5", entities)
        self.assertNotIn("may", entities)

        source = [{"text": "Employees are permitted to access corporate email on personal mobile devices."}]
        citations = [{"quoted_snippet": source[0]["text"]}]
        claim = Claim(
            raw_line="Employees may access corporate email on personal mobile devices [1].",
            cleaned_text="Employees may access corporate email on personal mobile devices",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(claim, source, citations)
        self.assertTrue(claim.is_supported, f"Valid modal 'may' claim rejected: {claim.failure_reasons}")

    def test_02_calendar_month_may_preserved_in_date_context(self):
        """Verifies calendar month May is correctly extracted and verified in date contexts."""
        date_cases = [
            "Policy effective May 15, 2025 across all branches.",
            "Published 1st of May 2024 for internal review.",
            "Regulations dated May 2023 apply to all subsidiaries.",
            "As of May 2026, remote work is standardized.",
        ]
        for t in date_cases:
            ents = _extract_numbers_and_entities(t)
            self.assertIn("month:5", ents, f"Failed to extract month:5 from date context: {t}")
            self.assertIn("may", ents, f"Failed to extract 'may' from date context: {t}")

        # Grounding verification with calendar month May
        source = [{"text": "The corporate security policy effective date is May 15, 2025."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        valid_claim = Claim(
            raw_line="The corporate security policy effective date is May 15, 2025 [1].",
            cleaned_text="The corporate security policy effective date is May 15, 2025",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(valid_claim, source, citations)
        self.assertTrue(valid_claim.is_supported)

        # Mismatched calendar month (October instead of May)
        invalid_month_claim = Claim(
            raw_line="The corporate security policy effective date is October 15, 2025 [1].",
            cleaned_text="The corporate security policy effective date is October 15, 2025",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(invalid_month_claim, source, citations)
        self.assertFalse(invalid_month_claim.is_supported)

    # ── 2. DOUBLE-NEGATIVE POLARITY INVERSION & PARAPHRASES ───────────────────
    def test_03_double_negative_source_rejects_direct_prohibition(self):
        """Verifies 'not prohibited' in source strictly rejects a claim asserting direct prohibition."""
        source = [{"text": "Employees are not prohibited from accessing corporate email on mobile devices."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        adversarial_claim = Claim(
            raw_line="Employees are prohibited from accessing corporate email on mobile devices [1].",
            cleaned_text="Employees are prohibited from accessing corporate email on mobile devices",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(adversarial_claim, source, citations)
        self.assertFalse(adversarial_claim.is_supported, "Adversarial prohibition claim was falsely approved!")
        self.assertTrue(any("polarity_reversal" in r for r in adversarial_claim.failure_reasons))

    def test_04_double_negative_source_accepts_affirmative_paraphrases(self):
        """Verifies 'not prohibited' in source accepts legitimate affirmative permission paraphrases."""
        source = [{"text": "Employees are not prohibited from accessing corporate email on mobile devices."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        # Affirmative paraphrase with 'may'
        claim_may = Claim(
            raw_line="Employees may access corporate email on mobile devices [1].",
            cleaned_text="Employees may access corporate email on mobile devices",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(claim_may, source, citations)
        self.assertTrue(claim_may.is_supported, f"Valid affirmative paraphrase 'may' failed: {claim_may.failure_reasons}")

        # Affirmative paraphrase with 'are permitted'
        claim_permitted = Claim(
            raw_line="Employees are permitted to access corporate email on mobile devices [1].",
            cleaned_text="Employees are permitted to access corporate email on mobile devices",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(claim_permitted, source, citations)
        self.assertTrue(claim_permitted.is_supported, f"Valid affirmative paraphrase 'are permitted' failed: {claim_permitted.failure_reasons}")

    # ── 3. SINGLE-WORD ENTITY & GEOGRAPHIC SUBSTITUTION ───────────────────────
    def test_05_single_word_location_substitution_detected_and_rejected(self):
        """Detects single-word geographic substitutions like Maharashtra -> Gujarat."""
        source = [{"text": "Employees in Maharashtra office must follow local state statutory guidelines."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        # Adversarial substitution
        sub_claim = Claim(
            raw_line="Employees in Gujarat office must follow local state statutory guidelines [1].",
            cleaned_text="Employees in Gujarat office must follow local state statutory guidelines",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(sub_claim, source, citations)
        self.assertFalse(sub_claim.is_supported, "Substituted location 'Gujarat' was falsely approved!")
        self.assertTrue(any("unmatched_entities" in r for r in sub_claim.failure_reasons))

        # Ground truth match
        true_claim = Claim(
            raw_line="Employees in Maharashtra office must follow local state statutory guidelines [1].",
            cleaned_text="Employees in Maharashtra office must follow local state statutory guidelines",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(true_claim, source, citations)
        self.assertTrue(true_claim.is_supported)

    def test_06_single_word_vendor_technology_substitution_rejected(self):
        """Detects technology/vendor substitutions like Oracle -> AWS."""
        source = [{"text": "Corporate databases must be hosted on Oracle infrastructure."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        bad_claim = Claim(
            raw_line="Corporate databases must be hosted on AWS infrastructure [1].",
            cleaned_text="Corporate databases must be hosted on AWS infrastructure",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(bad_claim, source, citations)
        self.assertFalse(bad_claim.is_supported, "Vendor substitution Oracle -> AWS was falsely approved!")

    # ── 4. CONDITIONALITY MARKER COVERAGE ─────────────────────────────────────
    def test_07_contingent_upon_conditionality_loss_detected(self):
        """Detects when a claim removes 'contingent upon' prerequisite from source."""
        source = [{"text": "Equipment purchases are authorized contingent upon obtaining written budgetary sign-off."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        # Unconditional assertion (dropping condition)
        uncond_claim = Claim(
            raw_line="Equipment purchases are authorized for departmental staff [1].",
            cleaned_text="Equipment purchases are authorized for departmental staff",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(uncond_claim, source, citations)
        self.assertFalse(uncond_claim.is_supported, "Unconditional claim dropping 'contingent upon' was falsely approved!")
        self.assertTrue(any("conditionality_loss" in r for r in uncond_claim.failure_reasons))

        # Qualified assertion retaining condition
        qual_claim = Claim(
            raw_line="Equipment purchases are authorized contingent upon obtaining written sign-off [1].",
            cleaned_text="Equipment purchases are authorized contingent upon obtaining written sign-off",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(qual_claim, source, citations)
        self.assertTrue(qual_claim.is_supported, f"Qualified claim failed: {qual_claim.failure_reasons}")

    def test_08_provided_that_condition_loss_detected(self):
        """Detects conditionality loss for 'provided that' construction."""
        source = [{"text": "Travel reimbursement is granted provided that receipts are submitted within 30 days."}]
        citations = [{"quoted_snippet": source[0]["text"]}]

        uncond = Claim(
            raw_line="Travel reimbursement is granted for all corporate travel [1].",
            cleaned_text="Travel reimbursement is granted for all corporate travel",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(uncond, source, citations)
        self.assertFalse(uncond.is_supported)

    # ── 5. MULTI-CITATION CLAIM ATTRIBUTION & SWAPPED CITATIONS ───────────────
    def test_09_swapped_citations_in_compound_sentence_strictly_rejected(self):
        """Exact swapped-citation reproduction: Policy A (AES-256) and Policy B (TLS 1.3) swapped."""
        passages = [
            {"text": "Policy A mandates AES-256 encryption for all database records."},
            {"text": "Policy B mandates TLS 1.3 for external network communications."},
        ]
        citations = [
            {"quoted_snippet": passages[0]["text"]},
            {"quoted_snippet": passages[1]["text"]},
        ]

        # Swapped: Policy A cites [2] (TLS 1.3), Policy B cites [1] (AES-256)
        swapped_claim = Claim(
            raw_line="Policy A mandates TLS 1.3 [2], and Policy B mandates AES-256 [1].",
            cleaned_text="Policy A mandates TLS 1.3 , and Policy B mandates AES-256",
            citation_indices=[1, 2],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(swapped_claim, passages, citations)
        self.assertFalse(swapped_claim.is_supported, "Swapped citation claim was falsely approved!")

        # Correctly attributed claim
        correct_claim = Claim(
            raw_line="Policy A mandates AES-256 [1], and Policy B mandates TLS 1.3 [2].",
            cleaned_text="Policy A mandates AES-256 , and Policy B mandates TLS 1.3",
            citation_indices=[1, 2],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(correct_claim, passages, citations)
        self.assertTrue(correct_claim.is_supported, f"Correctly attributed claim failed: {correct_claim.failure_reasons}")

    # ── 6. NEGATION SCOPE ACROSS CONJUNCTIONS ─────────────────────────────────
    def test_10_negation_scope_not_severed_by_conjunction_and(self):
        """Verifies 'not allow X and Y' is not severed into an unnegated Y noun phrase."""
        src = "The company does not allow personal vehicle mileage and unapproved luxury accommodation expenses."
        source = [{"text": src}]
        citations = [{"quoted_snippet": src}]

        claim_text = "The policy does not allow personal vehicle mileage and unapproved luxury accommodation expenses [1]."
        clauses = _split_into_clauses(claim_text)
        # Should NOT split into an orphaned noun phrase
        self.assertEqual(len(clauses), 1, f"Erroneously split coordinate phrase: {clauses}")

        claim = Claim(
            raw_line=claim_text,
            cleaned_text="The policy does not allow personal vehicle mileage and unapproved luxury accommodation expenses",
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )
        verify_claim_grounding(claim, source, citations)
        self.assertTrue(claim.is_supported, f"Valid negated coordinate claim rejected: {claim.failure_reasons}")

    # ── 7. SAFE PRUNING OF MIXED BULLETS ──────────────────────────────────────
    def test_11_mixed_bullet_with_unsupported_clause_pruned_conservatively(self):
        """Verifies compound claim with 1 supported clause and 1 fabricated clause is pruned without corruption."""
        passages = [
            {"text": "Employees may travel by train for official business."},
            {"text": "Standard hotel allowance is $150 per night across all domestic branches."}
        ]
        citations = [
            {"quoted_snippet": passages[0]["text"]},
            {"quoted_snippet": passages[1]["text"]}
        ]

        draft = (
            "Based on Corporate Travel Policy:\n"
            "• Employees may travel by train [1] and may book luxury private jets [1].\n"
            "• Standard hotel allowance is $150 per night [2]."
        )

        audit = audit_citations_and_claims(draft, passages, citations)
        self.assertTrue(audit.has_pruned_claims)
        self.assertEqual(len(audit.supported_claims), 1)
        self.assertEqual(len(audit.unsupported_claims), 1)

        # The fabricated luxury private jet bullet must NOT survive into final text
        self.assertNotIn("luxury private jets", audit.pruned_draft_answer)
        # The valid hotel allowance bullet must survive
        self.assertIn("Standard hotel allowance is $150 per night", audit.pruned_draft_answer)


if __name__ == "__main__":
    unittest.main()

