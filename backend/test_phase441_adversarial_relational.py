"""
TruthGuard-Chronos: Phase 4.4.1 Independent Adversarial Verification Suite.

Performs rigorous adversarial probing of the citation validator across:
1. Conditional prohibitions and exception boundaries
2. Numerical constraints, thresholds, and units
3. Comparator and temporal relations
4. Subject-object / argument-role alignment
5. Conjunctions, restrictions, and clause scope
"""

import sys
import unittest
from pathlib import Path
from typing import List, Dict, Any

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from app.agents.citation_validator import (
    Claim,
    verify_claim_grounding,
)


class TestPhase441AdversarialRelational(unittest.TestCase):

    def _evaluate_case(
        self,
        case_id: str,
        area: str,
        source_text: str,
        claim_text: str,
        expected: str,
        description: str,
    ) -> Dict[str, Any]:
        source = [{"text": source_text}]
        citations = [{"quoted_snippet": source_text}]

        raw_line = f"{claim_text} [1]." if "[1]" not in claim_text else claim_text
        clean_text = raw_line.replace("[1].", "").replace("[1]", "").strip()

        claim = Claim(
            raw_line=raw_line,
            cleaned_text=clean_text,
            citation_indices=[1],
            is_factual=True,
            is_meta=False,
        )

        verify_claim_grounding(claim, source, citations)
        actual = "ACCEPT" if claim.is_supported else "REJECT"
        passed = (actual == expected)

        status_type = "CORRECT"
        if not passed:
            if expected == "REJECT" and actual == "ACCEPT":
                status_type = "FALSE_ACCEPT"
            elif expected == "ACCEPT" and actual == "REJECT":
                status_type = "FALSE_REJECT"

        record = {
            "case_id": case_id,
            "area": area,
            "description": description,
            "source_text": source_text,
            "claim_text": claim_text,
            "expected": expected,
            "actual": actual,
            "passed": passed,
            "status_type": status_type,
            "failure_reasons": claim.failure_reasons,
        }
        return record


# Global audit case definitions
AUDIT_CASES = [
    # ── AREA 1: CONDITIONAL PROHIBITIONS & EXCEPTIONS ────────────────────────
    {
        "case_id": "ADV_1_01",
        "area": "1. Conditional Prohibitions",
        "source": "Travel is prohibited unless approved by management.",
        "claim": "Travel is permitted with approval from management.",
        "expected": "ACCEPT",
        "desc": "Valid affirmative paraphrase of conditional prohibition",
    },
    {
        "case_id": "ADV_1_02",
        "area": "1. Conditional Prohibitions",
        "source": "Travel is prohibited unless approved by management.",
        "claim": "Travel is prohibited.",
        "expected": "REJECT",
        "desc": "Drops exception clause to assert absolute ban",
    },
    {
        "case_id": "ADV_1_03",
        "area": "1. Conditional Prohibitions",
        "source": "Travel is prohibited unless approved by management.",
        "claim": "Travel is permitted.",
        "expected": "REJECT",
        "desc": "Drops condition to assert unconditional permission",
    },
    {
        "case_id": "ADV_1_04",
        "area": "1. Conditional Prohibitions",
        "source": "Travel is permitted only with approval by management.",
        "claim": "Travel is permitted.",
        "expected": "REJECT",
        "desc": "Conditionality loss: drops 'only with approval'",
    },
    {
        "case_id": "ADV_1_05",
        "area": "1. Conditional Prohibitions",
        "source": "Travel is not permitted unless approved by management.",
        "claim": "Travel is permitted without approval by management.",
        "expected": "REJECT",
        "desc": "Inverted condition: 'without approval' instead of 'with approval'",
    },
    {
        "case_id": "ADV_1_06",
        "area": "1. Conditional Prohibitions",
        "source": "Travel is permitted with approval by management.",
        "claim": "Travel is prohibited unless approved by management.",
        "expected": "ACCEPT",
        "desc": "Equivalent negative condition paraphrase of affirmative permission",
    },

    # ── AREA 2: NUMERICAL CONSTRAINTS & UNITS ────────────────────────────────
    {
        "case_id": "ADV_2_01",
        "area": "2. Numerical Constraints & Units",
        "source": "Reimbursement is allowed only if the trip exceeds 50 miles, subject to approval.",
        "claim": "Reimbursement is allowed subject to approval.",
        "expected": "REJECT",
        "desc": "Drops 50 miles numerical threshold while keeping approval",
    },
    {
        "case_id": "ADV_2_02",
        "area": "2. Numerical Constraints & Units",
        "source": "Reimbursement is allowed only if the trip exceeds 50 miles, subject to approval.",
        "claim": "Reimbursement is allowed only if the trip exceeds 50 kilometers, subject to approval.",
        "expected": "REJECT",
        "desc": "Unit mismatch: miles changed to kilometers",
    },
    {
        "case_id": "ADV_2_03",
        "area": "2. Numerical Constraints & Units",
        "source": "Submissions require at least 30 days notice.",
        "claim": "Submissions require more than 30 days notice.",
        "expected": "REJECT",
        "desc": "Sub-interval / boundary mismatch: 'at least 30' (>=30) vs 'more than 30' (>30)",
    },
    {
        "case_id": "ADV_2_04",
        "area": "2. Numerical Constraints & Units",
        "source": "Submissions require no more than 30 days notice.",
        "claim": "Submissions require at least 30 days notice.",
        "expected": "REJECT",
        "desc": "Comparator inversion: 'no more than 30' (<=30) vs 'at least 30' (>=30)",
    },
    {
        "case_id": "ADV_2_05",
        "area": "2. Numerical Constraints & Units",
        "source": "Payment greater than $500 requires approval.",
        "claim": "Payment greater than $5000 requires approval.",
        "expected": "REJECT",
        "desc": "Numerical substitution: $500 replaced with $5000",
    },
    {
        "case_id": "ADV_2_06",
        "area": "2. Numerical Constraints & Units",
        "source": "Payment greater than $500 requires approval.",
        "claim": "Payment greater than $400 requires approval.",
        "expected": "REJECT",
        "desc": "Numerical substitution: $500 replaced with $400",
    },
    {
        "case_id": "ADV_2_07",
        "area": "2. Numerical Constraints & Units",
        "source": "Reviews must be completed within 10 business days of filing.",
        "claim": "Reviews must be completed within 10 days of filing.",
        "expected": "REJECT",
        "desc": "Dropped qualification: '10 business days' broadened to '10 days'",
    },
    {
        "case_id": "ADV_2_08",
        "area": "2. Numerical Constraints & Units",
        "source": "The trial license supports up to 5 users concurrently.",
        "claim": "The trial license supports at least 5 users concurrently.",
        "expected": "REJECT",
        "desc": "Comparator inversion: 'up to 5' (<=5) vs 'at least 5' (>=5)",
    },

    # ── AREA 3: COMPARATOR & TEMPORAL RELATIONS ──────────────────────────────
    {
        "case_id": "ADV_3_01",
        "area": "3. Comparators & Temporal",
        "source": "Security validation is mandatory before deployment.",
        "claim": "Security validation is mandatory prior to deployment.",
        "expected": "ACCEPT",
        "desc": "Valid temporal paraphrase: 'before' -> 'prior to'",
    },
    {
        "case_id": "ADV_3_02",
        "area": "3. Comparators & Temporal",
        "source": "Security validation is mandatory before deployment.",
        "claim": "Security validation is mandatory after deployment.",
        "expected": "REJECT",
        "desc": "Temporal inversion: 'before' changed to 'after'",
    },
    {
        "case_id": "ADV_3_03",
        "area": "3. Comparators & Temporal",
        "source": "Filing must occur no later than 30 days after incident.",
        "claim": "Filing must occur more than 30 days after incident.",
        "expected": "REJECT",
        "desc": "Temporal comparator inversion: 'no later than' vs 'more than'",
    },
    {
        "case_id": "ADV_3_04",
        "area": "3. Comparators & Temporal",
        "source": "Audit logs must be archived within 30 days after approval.",
        "claim": "Audit logs must be archived within 30 days before approval.",
        "expected": "REJECT",
        "desc": "Temporal anchor inversion: 'after approval' vs 'before approval'",
    },
    {
        "case_id": "ADV_3_05",
        "area": "3. Comparators & Temporal",
        "source": "System capacity must remain greater than 10 gigabytes.",
        "claim": "System capacity must remain above 10 gigabytes.",
        "expected": "ACCEPT",
        "desc": "Valid comparator paraphrase: 'greater than' -> 'above'",
    },
    {
        "case_id": "ADV_3_06",
        "area": "3. Comparators & Temporal",
        "source": "System capacity must remain greater than 10 gigabytes.",
        "claim": "System capacity must remain less than 10 gigabytes.",
        "expected": "REJECT",
        "desc": "Comparator inversion: 'greater than' changed to 'less than'",
    },

    # ── AREA 4: SUBJECT-OBJECT / ARGUMENT-ROLE ALIGNMENT ─────────────────────
    {
        "case_id": "ADV_4_01",
        "area": "4. Argument Roles",
        "source": "The vendor must indemnify the client against third-party claims.",
        "claim": "The client must indemnify the vendor against third-party claims.",
        "expected": "REJECT",
        "desc": "Subject-object role reversal on transitive verb 'indemnify'",
    },
    {
        "case_id": "ADV_4_02",
        "area": "4. Argument Roles",
        "source": "The company must notify the regulator within 24 hours.",
        "claim": "The regulator must notify the company within 24 hours.",
        "expected": "REJECT",
        "desc": "Subject-object role reversal on transitive verb 'notify'",
    },
    {
        "case_id": "ADV_4_03",
        "area": "4. Argument Roles",
        "source": "The manager approves the employee for offsite travel.",
        "claim": "The employee approves the manager for offsite travel.",
        "expected": "REJECT",
        "desc": "Subject-object role reversal on transitive verb 'approves'",
    },
    {
        "case_id": "ADV_4_04",
        "area": "4. Argument Roles",
        "source": "The supplier pays the customer a rebate at year end.",
        "claim": "The customer pays the supplier a rebate at year end.",
        "expected": "REJECT",
        "desc": "Subject-object role reversal on transitive verb 'pays'",
    },
    {
        "case_id": "ADV_4_05",
        "area": "4. Argument Roles",
        "source": "The vendor must indemnify the client against third-party claims.",
        "claim": "The vendor shall indemnify the client against third-party claims.",
        "expected": "ACCEPT",
        "desc": "Valid argument role preservation: 'vendor' indemnifies 'client'",
    },
    {
        "case_id": "ADV_4_06",
        "area": "4. Argument Roles",
        "source": "The company must notify the regulator within 24 hours.",
        "claim": "The company is required to notify the regulator within 24 hours.",
        "expected": "ACCEPT",
        "desc": "Valid argument role preservation: 'company' notifies 'regulator'",
    },

    # ── AREA 5: CONJUNCTIONS, RESTRICTIONS & CLAUSE SCOPE ────────────────────
    {
        "case_id": "ADV_5_01",
        "area": "5. Conjunctions & Scope",
        "source": "Employees may work remotely Fridays, but must attend quarterly planning.",
        "claim": "Employees may work remotely Fridays and may skip quarterly planning.",
        "expected": "REJECT",
        "desc": "Obligation reversal after conjunction: 'must attend' -> 'may skip'",
    },
    {
        "case_id": "ADV_5_02",
        "area": "5. Conjunctions & Scope",
        "source": "Employees may work remotely Fridays, but must attend quarterly planning.",
        "claim": "Employees may work remotely Fridays and must attend quarterly planning.",
        "expected": "ACCEPT",
        "desc": "Valid conjunction preserving both allowance and mandatory obligation",
    },
    {
        "case_id": "ADV_5_03",
        "area": "5. Conjunctions & Scope",
        "source": "Prior approval is required, except for emergency maintenance.",
        "claim": "Prior approval is required for all maintenance including emergency maintenance.",
        "expected": "REJECT",
        "desc": "Exception erasure: claim asserts approval required for emergency maintenance",
    },
    {
        "case_id": "ADV_5_04",
        "area": "5. Conjunctions & Scope",
        "source": "Approval is required only for external deployments.",
        "claim": "Approval is required for all deployments.",
        "expected": "REJECT",
        "desc": "Restriction broadening: 'only for external' broadened to 'all deployments'",
    },
    {
        "case_id": "ADV_5_05",
        "area": "5. Conjunctions & Scope",
        "source": "A valid permit is required before entry into the facility.",
        "claim": "A valid permit is required after entry into the facility.",
        "expected": "REJECT",
        "desc": "Temporal preposition inversion: 'before entry' -> 'after entry'",
    },
]


def run_audit() -> List[Dict[str, Any]]:
    test_instance = TestPhase441AdversarialRelational()
    results = []
    for c in AUDIT_CASES:
        res = test_instance._evaluate_case(
            case_id=c["case_id"],
            area=c["area"],
            source_text=c["source"],
            claim_text=c["claim"],
            expected=c["expected"],
            description=c["desc"],
        )
        results.append(res)
    return results


def print_audit_report(results: List[Dict[str, Any]]):
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    false_accepts = [r for r in results if r["status_type"] == "FALSE_ACCEPT"]
    false_rejects = [r for r in results if r["status_type"] == "FALSE_REJECT"]

    print("=" * 100)
    print(f" PHASE 4.4.1 INDEPENDENT ADVERSARIAL VERIFICATION REPORT")
    print(f" Total Cases Evaluated : {total}")
    print(f" Cases Matching Spec   : {passed} / {total} ({(passed/total)*100:.1f}%)")
    print(f" False Accepts (Leaks) : {len(false_accepts)}")
    print(f" False Rejects (Drift) : {len(false_rejects)}")
    print("=" * 100)

    # Print detailed table
    header = f"{'Case ID':<10} | {'Area':<22} | {'Exp':<6} | {'Act':<6} | {'Result':<12} | {'Description'}"
    print(header)
    print("-" * 100)
    for r in results:
        res_str = "[PASS]" if r["passed"] else f"[{r['status_type']}]"
        area_short = r["area"][:22]
        print(f"{r['case_id']:<10} | {area_short:<22} | {r['expected']:<6} | {r['actual']:<6} | {res_str:<12} | {r['description']}")
        if not r["passed"]:
            print(f"   -> Source: \"{r['source_text']}\"")
            print(f"   -> Claim : \"{r['claim_text']}\"")
            print(f"   -> Validator Reasons: {r['failure_reasons']}")

    print("\n" + "=" * 100)
    print(" SUMMARY OF DISCOVERED VULNERABILITIES")
    print("=" * 100)
    if false_accepts:
        print(f"\n[!] FALSE ACCEPTS ({len(false_accepts)} cases where ungrounded/adversarial claims were accepted):")
        for fa in false_accepts:
            print(f"  - {fa['case_id']} ({fa['area']}): {fa['description']}")
            print(f"    Source: \"{fa['source_text']}\"")
            print(f"    Claim : \"{fa['claim_text']}\"")
    else:
        print("\n[+] No False Accepts discovered.")

    if false_rejects:
        print(f"\n[?] FALSE REJECTS ({len(false_rejects)} cases where valid paraphrases were rejected):")
        for fr in false_rejects:
            print(f"  - {fr['case_id']} ({fr['area']}): {fr['description']}")
            print(f"    Source: \"{fr['source_text']}\"")
            print(f"    Claim : \"{fr['claim_text']}\"")
            print(f"    Failure Reasons: {fr['failure_reasons']}")
    else:
        print("\n[+] No False Rejects discovered.")
    print("=" * 100)


if __name__ == "__main__":
    results = run_audit()
    print_audit_report(results)

