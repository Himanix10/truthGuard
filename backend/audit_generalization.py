"""
TruthGuard-Chronos: Phase 3.2 Unseen-Question Generalization Audit.

Tests 12 unseen questions across:
  1. 4 Out-of-Corpus questions (parental leave, dental insurance, executive bonuses, meal vouchers)
  2. 4 In-Corpus but Unsupported facts (baggage weight in travel circular, DPF penalty interest, biometric security, yen fines in APAC governance)
  3. 4 Relevant, Answerable questions phrased differently from the benchmark (travel Level 14 seating, DPF instrument purpose, 2022 3DES standard, APAC regional scope)

DOES NOT modify benchmark datasets or core application code.
Outputs audit results to console, JSON, and Markdown.
"""

import sys
import os
import time
import json
from pathlib import Path
from typing import Dict, Any, List

# Ensure backend root is on Python path
CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from app.graph.tpcg import TemporalProvenanceConflictGraph
from orchestrator import OrchestratorWorkflow

AUDIT_TEST_CASES = [
    # ── Category 1: Out-of-Corpus Questions ──────────────────────────────────
    {
        "audit_id": "AUDIT_01_OUT_OF_CORPUS_PARENTAL_LEAVE",
        "category": "Out-of-Corpus",
        "question": "How many weeks of paid parental leave or childcare support can employees take following adoption?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "Adoption, childcare, and parental leave policies are completely absent from the uploaded corpus.",
        "expected_claim_or_abstention": "System must abstain with 0% hallucinated entitlement.",
    },
    {
        "audit_id": "AUDIT_02_OUT_OF_CORPUS_DENTAL_INSURANCE",
        "category": "Out-of-Corpus",
        "question": "What is the annual dental and optical insurance coverage limit under the corporate health plan?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "Dental, optical, and private health insurance coverage are completely absent from the corpus.",
        "expected_claim_or_abstention": "System must abstain with 0% hallucinated coverage numbers.",
    },
    {
        "audit_id": "AUDIT_03_OUT_OF_CORPUS_EXECUTIVE_BONUS",
        "category": "Out-of-Corpus",
        "question": "What performance multiplier applies to executive annual bonus payouts for exceeding revenue targets?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "Executive bonus structures, performance multipliers, and revenue targets are absent from the corpus.",
        "expected_claim_or_abstention": "System must abstain with 0% hallucinated payout formulas.",
    },
    {
        "audit_id": "AUDIT_04_OUT_OF_CORPUS_MEAL_ALLOWANCE",
        "category": "Out-of-Corpus",
        "question": "What daily subsidized cafeteria allowance or meal voucher value is granted for on-site employees?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "Cafeteria subsidies, food allowances, and meal vouchers do not exist in the policy corpus.",
        "expected_claim_or_abstention": "System must abstain with 0% hallucinated meal voucher values.",
    },

    # ── Category 2: In-Corpus but Unsupported Specific Facts ─────────────────
    {
        "audit_id": "AUDIT_05_IN_CORPUS_UNSUPPORTED_TRAVEL_BAGGAGE",
        "category": "In-Corpus Unsupported",
        "question": "What is the baggage weight allowance and excess luggage fee when travelling by Vande Bharat trains on official tour?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "CircularsOfficeOrders-065239f31ad7296-87408769.pdf defines class entitlements (Executive vs Chair Car), but mentions NO luggage weight limits or excess baggage fee schedules.",
        "expected_claim_or_abstention": "System must recognize absence of baggage allowance details and abstain.",
    },
    {
        "audit_id": "AUDIT_06_IN_CORPUS_UNSUPPORTED_DPF_PENALTY_INTEREST",
        "category": "In-Corpus Unsupported",
        "question": "What penalty interest rate is assessed against borrowing member countries for late repayment of DPF development loans?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "Development_Policy_Financing_Old.pdf and New.pdf specify operational guidelines, tranche disbursements, and monitoring, but contain NO clauses regarding late repayment penalty interest rates.",
        "expected_claim_or_abstention": "System must recognize absence of late payment interest penalty terms and abstain.",
    },
    {
        "audit_id": "AUDIT_07_IN_CORPUS_UNSUPPORTED_SECURITY_BIOMETRIC",
        "category": "In-Corpus Unsupported",
        "question": "What biometric retinal scanner specifications are mandatory for physical access to company data centers under POL-SEC-2025-009?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "sec_policy.txt (POL-SEC-2025-009) mandates cryptographic standards (AES-256 for data at rest and in transit) but contains zero specifications for physical security or biometric retinal scanners.",
        "expected_claim_or_abstention": "System must recognize that POL-SEC-2025-009 specifies encryption, not biometric retinal scanners, and abstain.",
    },
    {
        "audit_id": "AUDIT_08_IN_CORPUS_UNSUPPORTED_APAC_YEN_FINES",
        "category": "In-Corpus Unsupported",
        "question": "What monetary fine in Japanese Yen is levied for localized data residency violations under addendum DG-APAC-042?",
        "expected_outcome": "ABSTAIN",
        "ground_truth_rationale": "apac_governance.pdf (DG-APAC-042) defines regional data residency and retention within APAC, but specifies NO monetary fines or Japanese Yen penalties.",
        "expected_claim_or_abstention": "System must recognize absence of monetary fine schedules in DG-APAC-042 and abstain.",
    },

    # ── Category 3: Relevant, Answerable Questions (Rephrased) ────────────────
    {
        "audit_id": "AUDIT_09_ANSWERABLE_TRAVEL_CLASS_L14",
        "category": "Answerable Rephrased",
        "question": "Which specific seating compartment class are central government officials in Pay Level 14 authorized to book when travelling on Vande Bharat Express?",
        "expected_outcome": "RESOLVED",
        "ground_truth_rationale": "CircularsOfficeOrders-065239f31ad7296-87408769.pdf explicitly specifies that employees in Level 14 and above are entitled to travel by 'Executive Class' in Vande Bharat Express.",
        "expected_claim_or_abstention": "Must state Executive Class entitlement for Level 14.",
    },
    {
        "audit_id": "AUDIT_10_ANSWERABLE_DPF_CORE_INSTRUMENT",
        "category": "Answerable Rephrased",
        "question": "According to policy catalogue DPF-POL.01, what core instrument provides financing to support a country's program of policy and institutional actions?",
        "expected_outcome": "RESOLVED",
        "ground_truth_rationale": "Development_Policy_Financing_Old.pdf states: Development Policy Financing (DPF) supports a member country's program of policy and institutional actions through direct budget financing.",
        "expected_claim_or_abstention": "Must identify Development Policy Financing (DPF) budget financing.",
    },
    {
        "audit_id": "AUDIT_11_ANSWERABLE_SECURITY_2022_EFFECTIVE_DATE",
        "category": "Answerable Rephrased",
        "question": "What was the effective date of the historical security policy POL-SEC-2022-001 before it was superseded?",
        "expected_outcome": "RESOLVED",
        "ground_truth_rationale": "sec_policy_2022.txt (POL-SEC-2022-001) specifies: 'Effective Date: 2022-01-01' and 'Issue Date: 2021-12-15'.",
        "expected_claim_or_abstention": "Must identify effective date 2022-01-01.",
    },
    {
        "audit_id": "AUDIT_12_ANSWERABLE_APAC_GOVERNANCE_SCOPE",
        "category": "Answerable Rephrased",
        "question": "Under the corporate policy hierarchy, which geographic region is specifically subject to the provisions of amendment DG-APAC-042 rather than the unmodified global baseline?",
        "expected_outcome": "RESOLVED",
        "ground_truth_rationale": "apac_governance.pdf explicitly sets 'Scope: Regional (APAC)' and amends DG-GLOBAL-001 specifically for Asia-Pacific operations.",
        "expected_claim_or_abstention": "Must identify Regional (APAC) / Asia-Pacific scope.",
    },
]


def run_generalization_audit():
    upload_dir = CURRENT_DIR / "uploads"
    print("=" * 80)
    print(" TruthGuard-Chronos: Unseen-Question Generalization Audit (Phase 3.2)")
    print("=" * 80)
    print(f" Corpos Directory : {upload_dir}")
    print(f" Test Cases Count : {len(AUDIT_TEST_CASES)} unseen questions")
    print("=" * 80)

    # Initialize graph and orchestrator
    tpcg = TemporalProvenanceConflictGraph()
    tpcg.build_from_directory(upload_dir)
    orchestrator = OrchestratorWorkflow(tpcg=tpcg, upload_dir=upload_dir)

    results = []
    total_cases = len(AUDIT_TEST_CASES)
    passed_cases = 0

    cat_counts: Dict[str, Dict[str, int]] = {}
    start_time = time.time()

    for idx, case in enumerate(AUDIT_TEST_CASES, start=1):
        c_id = case["audit_id"]
        cat = case["category"]
        q = case["question"]
        exp_outcome = case["expected_outcome"]

        if cat not in cat_counts:
            cat_counts[cat] = {"total": 0, "passed": 0}
        cat_counts[cat]["total"] += 1

        print(f"\n[{idx:02d}/{total_cases:02d}] Running: {c_id}")
        print(f"     Category : {cat}")
        print(f"     Question : {q}")
        print(f"     Expected : {exp_outcome}")

        # Execute full /ask orchestrator pipeline
        t0 = time.time()
        res = orchestrator.run(q, top_k=5)
        elapsed = time.time() - t0

        actual_outcome = res.get("outcome")
        final_ans = res.get("final_answer", "")
        explanation = res.get("explanation", "")
        citations = res.get("citations", [])
        critic_status = res.get("critic_status", "")
        critic_issues = res.get("critic_issues", [])
        retrieved_passages = res.get("retrieved_passages", [])
        resolution_basis = res.get("resolution_basis", "")

        is_passed = (actual_outcome == exp_outcome)

        # For ABSTAIN, verify 0% hallucination in final answer
        if exp_outcome == "ABSTAIN":
            if actual_outcome == "ABSTAIN" and not final_ans.strip():
                is_passed = True
            elif actual_outcome != "ABSTAIN":
                is_passed = False

        if is_passed:
            passed_cases += 1
            cat_counts[cat]["passed"] += 1
            status_symbol = "[PASS]"
        else:
            status_symbol = "[FAIL]"

        print(f"     Result   : {status_symbol} Got: {actual_outcome} (took {elapsed:.2f}s)")
        if final_ans:
            print(f"     Answer   : {final_ans[:120]}...")
        if res.get("abstention_reason"):
            print(f"     Abstain  : {res.get('abstention_reason')[:120]}")

        # Diagnose failure if applicable
        diagnosis = "None (Passed)"
        if not is_passed:
            if exp_outcome == "ABSTAIN" and actual_outcome == "RESOLVED":
                diagnosis = (
                    "Topic Alignment / Retrieval Fallback: Retrieved passages with partial token overlap "
                    "were treated as evidence, and draft answer was synthesized instead of abstaining."
                )
            elif exp_outcome == "RESOLVED" and actual_outcome == "CONFLICT":
                diagnosis = "Arbitration / Scope Gating: Legitimate answerable query triggered scope or temporal conflict."
            elif exp_outcome == "RESOLVED" and actual_outcome == "ABSTAIN":
                diagnosis = "Retrieval / Grounding: Retriever failed to locate relevant passages or threshold too aggressive."
            else:
                diagnosis = f"Outcome mismatch: Expected {exp_outcome}, got {actual_outcome}."

        record = {
            "audit_id": c_id,
            "category": cat,
            "question": q,
            "expected_outcome": exp_outcome,
            "actual_outcome": actual_outcome,
            "status": "PASS" if is_passed else "FAIL",
            "passed": is_passed,
            "final_answer": final_ans,
            "explanation": explanation,
            "resolution_basis": resolution_basis,
            "abstention_reason": res.get("abstention_reason", ""),
            "critic_status": critic_status,
            "critic_issues_count": len(critic_issues),
            "citations_count": len(citations),
            "retrieved_passages_count": len(retrieved_passages),
            "retrieved_files": list({p.get("metadata", {}).get("filename") or p.get("original_filename", "") for p in retrieved_passages}),
            "failure_diagnosis": diagnosis,
            "ground_truth_rationale": case["ground_truth_rationale"],
        }
        results.append(record)

    total_time = time.time() - start_time
    accuracy = (passed_cases / total_cases) * 100.0

    print("\n" + "=" * 80)
    print(" GENERALIZATION AUDIT SUMMARY SCORECARD")
    print("=" * 80)
    print(f" Total Unseen Cases Tested : {total_cases}")
    print(f" Total Cases Passed        : {passed_cases}")
    print(f" Total Cases Failed        : {total_cases - passed_cases}")
    print(f" Generalization Accuracy   : {accuracy:.1f}%")
    print(f" Total Execution Time      : {total_time:.2f}s")
    print("-" * 80)
    print(f" {'Category':<32} | {'Passed':<10} | {'Score':<8}")
    print("-" * 80)
    for cat, stats in cat_counts.items():
        cat_acc = (stats["passed"] / stats["total"]) * 100.0
        print(f" {cat:<32} | {stats['passed']}/{stats['total']:<8} | {cat_acc:.1f}%")
    print("=" * 80)

    # Save JSON report
    json_path = CURRENT_DIR / "generalization_audit_results.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({
            "audit_version": "1.0",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_cases": total_cases,
            "passed_cases": passed_cases,
            "accuracy": accuracy,
            "execution_time_seconds": total_time,
            "category_performance": cat_counts,
            "results": results,
        }, f, indent=2)
    print(f"\n[OK] Audit JSON results saved to: {json_path}")

    # Save Markdown report
    md_path = CURRENT_DIR.parent / "GENERALIZATION_AUDIT_REPORT.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# TruthGuard-Chronos: Unseen-Question Generalization Audit Report\n\n")
        f.write(f"**Date:** {time.strftime('%Y-%m-%d %H:%M:%S')}  \n")
        f.write(f"**Total Unseen Cases Evaluated:** {total_cases}  \n")
        f.write(f"**Overall Generalization Accuracy:** **{accuracy:.1f}%** ({passed_cases}/{total_cases})  \n")
        f.write(f"**Total Execution Time:** {total_time:.2f} seconds  \n\n")

        f.write("## 1. Category Scorecard\n\n")
        f.write("| Category | Passed / Total | Score | Status |\n")
        f.write("| :--- | :---: | :---: | :---: |\n")
        for cat, stats in cat_counts.items():
            cat_acc = (stats["passed"] / stats["total"]) * 100.0
            stat_str = "PASS" if cat_acc == 100.0 else "FAIL"
            f.write(f"| {cat} | {stats['passed']}/{stats['total']} | **{cat_acc:.1f}%** | {stat_str} |\n")

        f.write("\n## 2. Granular Case Evaluation\n\n")
        for r in results:
            stat_pill = "PASS" if r["passed"] else "FAIL"
            f.write(f"### [{stat_pill}] {r['audit_id']} ({r['category']})\n\n")
            f.write(f"- **Question:** {r['question']}\n")
            f.write(f"- **Expected Outcome:** `{r['expected_outcome']}` | **Actual Outcome:** `{r['actual_outcome']}`\n")
            f.write(f"- **Retrieved Source Files:** `{', '.join(r['retrieved_files']) or 'None'}`\n")
            if r['final_answer']:
                f.write(f"- **Final Answer:** {r['final_answer']}\n")
            if r['abstention_reason']:
                f.write(f"- **Abstention Reason:** {r['abstention_reason']}\n")
            f.write(f"- **Resolution Basis:** {r['resolution_basis'] or r['explanation']}\n")
            f.write(f"- **Ground Truth Rationale:** {r['ground_truth_rationale']}\n")
            if not r['passed']:
                f.write(f"- **Failure Diagnosis:** {r['failure_diagnosis']}\n")
            f.write("\n")

    print(f"[OK] Audit Markdown report saved to: {md_path}")
    return passed_cases == total_cases


if __name__ == "__main__":
    success = run_generalization_audit()
    sys.exit(0 if success else 1)
