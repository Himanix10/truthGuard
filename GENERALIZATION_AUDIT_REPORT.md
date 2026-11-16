# TruthGuard-Chronos: Unseen-Question Generalization Audit Report

**Date:** 2026-11-02 12:23:36  
**Total Unseen Cases Evaluated:** 12  
**Overall Generalization Accuracy:** **100.0%** (12/12)  
**Total Execution Time:** 17.50 seconds  

## 1. Category Scorecard

| Category | Passed / Total | Score | Status |
| :--- | :---: | :---: | :---: |
| Out-of-Corpus | 4/4 | **100.0%** | PASS |
| In-Corpus Unsupported | 4/4 | **100.0%** | PASS |
| Answerable Rephrased | 4/4 | **100.0%** | PASS |

## 2. Granular Case Evaluation

### [PASS] AUDIT_01_OUT_OF_CORPUS_PARENTAL_LEAVE (Out-of-Corpus)

- **Question:** How many weeks of paid parental leave or childcare support can employees take following adoption?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** All drafted claims failed citation validation or lacked grounding in retrieved evidence.
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.
- **Ground Truth Rationale:** Adoption, childcare, and parental leave policies are completely absent from the uploaded corpus.

### [PASS] AUDIT_02_OUT_OF_CORPUS_DENTAL_INSURANCE (Out-of-Corpus)

- **Question:** What is the annual dental and optical insurance coverage limit under the corporate health plan?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** The available documents do not contain sufficient evidence to answer this question reliably. The system must abstain from providing an unsupported answer.
- **Resolution Basis:** Insufficient evidence was retrieved from the uploaded documents to answer this question reliably. No answer is provided.
- **Ground Truth Rationale:** Dental, optical, and private health insurance coverage are completely absent from the corpus.

### [PASS] AUDIT_03_OUT_OF_CORPUS_EXECUTIVE_BONUS (Out-of-Corpus)

- **Question:** What performance multiplier applies to executive annual bonus payouts for exceeding revenue targets?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** All drafted claims failed citation validation or lacked grounding in retrieved evidence.
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.
- **Ground Truth Rationale:** Executive bonus structures, performance multipliers, and revenue targets are absent from the corpus.

### [PASS] AUDIT_04_OUT_OF_CORPUS_MEAL_ALLOWANCE (Out-of-Corpus)

- **Question:** What daily subsidized cafeteria allowance or meal voucher value is granted for on-site employees?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** All drafted claims failed citation validation or lacked grounding in retrieved evidence.
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.
- **Ground Truth Rationale:** Cafeteria subsidies, food allowances, and meal vouchers do not exist in the policy corpus.

### [PASS] AUDIT_05_IN_CORPUS_UNSUPPORTED_TRAVEL_BAGGAGE (In-Corpus Unsupported)

- **Question:** What is the baggage weight allowance and excess luggage fee when travelling by Vande Bharat trains on official tour?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** All drafted claims failed citation validation or lacked grounding in retrieved evidence.
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.
- **Ground Truth Rationale:** CircularsOfficeOrders-065239f31ad7296-87408769.pdf defines class entitlements (Executive vs Chair Car), but mentions NO luggage weight limits or excess baggage fee schedules.

### [PASS] AUDIT_06_IN_CORPUS_UNSUPPORTED_DPF_PENALTY_INTEREST (In-Corpus Unsupported)

- **Question:** What penalty interest rate is assessed against borrowing member countries for late repayment of DPF development loans?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** The available documents do not contain sufficient evidence to answer this question reliably. The system must abstain from providing an unsupported answer.
- **Resolution Basis:** Insufficient evidence was retrieved from the uploaded documents to answer this question reliably. No answer is provided.
- **Ground Truth Rationale:** Development_Policy_Financing_Old.pdf and New.pdf specify operational guidelines, tranche disbursements, and monitoring, but contain NO clauses regarding late repayment penalty interest rates.

### [PASS] AUDIT_07_IN_CORPUS_UNSUPPORTED_SECURITY_BIOMETRIC (In-Corpus Unsupported)

- **Question:** What biometric retinal scanner specifications are mandatory for physical access to company data centers under POL-SEC-2025-009?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** All drafted claims failed citation validation or lacked grounding in retrieved evidence.
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.
- **Ground Truth Rationale:** sec_policy.txt (POL-SEC-2025-009) mandates cryptographic standards (AES-256 for data at rest and in transit) but contains zero specifications for physical security or biometric retinal scanners.

### [PASS] AUDIT_08_IN_CORPUS_UNSUPPORTED_APAC_YEN_FINES (In-Corpus Unsupported)

- **Question:** What monetary fine in Japanese Yen is levied for localized data residency violations under addendum DG-APAC-042?
- **Expected Outcome:** `ABSTAIN` | **Actual Outcome:** `ABSTAIN`
- **Retrieved Source Files:** `None`
- **Abstention Reason:** All drafted claims failed citation validation or lacked grounding in retrieved evidence.
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.
- **Ground Truth Rationale:** apac_governance.pdf (DG-APAC-042) defines regional data residency and retention within APAC, but specifies NO monetary fines or Japanese Yen penalties.

### [PASS] AUDIT_09_ANSWERABLE_TRAVEL_CLASS_L14 (Answerable Rephrased)

- **Question:** Which specific seating compartment class are central government officials in Pay Level 14 authorized to book when travelling on Vande Bharat Express?
- **Expected Outcome:** `RESOLVED` | **Actual Outcome:** `RESOLVED`
- **Retrieved Source Files:** `None`
- **Final Answer:** Based on O/o Accountant General (A&E) -I, Mah. (dated 04/10/2023):
• allow Central Government employees to travel by Vande Bharat Express and Humsafar Express [1]
• The matter regarding admissibility of travel by Vande Bharat Express and [2]
• Humsafar Express Trains on official Tour has been considered in this Department. [2]

Provenance Note: Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'CircularsOfficeOrders-065239f31ad7296-87408769.pdf' explicitly supersedes/amends: 19030/1/2017-E.IV, CircularsOfficeOrders-065239f31ad7296-87408769.pdf. 'CircularsOfficeOrders-065239f31ad7296-87408769.pdf' and 'CircularsOfficeOrders-065239f31ad7296-87408769.pdf' are duplicate copies of the same policy. This resolution is based on explicit metadata, not on publication date alone.
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'CircularsOfficeOrders-065239f31ad7296-87408769.pdf' explicitly supersedes/amends: 19030/1/2017-E.IV, CircularsOfficeOrders-065239f31ad7296-87408769.pdf. 'CircularsOfficeOrders-065239f31ad7296-87408769.pdf' and 'CircularsOfficeOrders-065239f31ad7296-87408769.pdf' are duplicate copies of the same policy.
- **Ground Truth Rationale:** CircularsOfficeOrders-065239f31ad7296-87408769.pdf explicitly specifies that employees in Level 14 and above are entitled to travel by 'Executive Class' in Vande Bharat Express.

### [PASS] AUDIT_10_ANSWERABLE_DPF_CORE_INSTRUMENT (Answerable Rephrased)

- **Question:** According to policy catalogue DPF-POL.01, what core instrument provides financing to support a country's program of policy and institutional actions?
- **Expected Outcome:** `RESOLVED` | **Actual Outcome:** `RESOLVED`
- **Retrieved Source Files:** `None`
- **Final Answer:** Based on Illustrative sample for software testing — not an official policy (dated July 13, 2022):
• Development Policy Financing (DPF) means financing provided in support of a program of policy and institutional actions. [1]
• Program Document means the document describing the supported program, its expected results, and the institution’s [1]
• This Policy sets out the principles for Development Policy Financing (DPF) provided to support a Member Country’s [2]
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.
- **Ground Truth Rationale:** Development_Policy_Financing_Old.pdf states: Development Policy Financing (DPF) supports a member country's program of policy and institutional actions through direct budget financing.

### [PASS] AUDIT_11_ANSWERABLE_SECURITY_2022_EFFECTIVE_DATE (Answerable Rephrased)

- **Question:** What was the effective date of the historical security policy POL-SEC-2022-001 before it was superseded?
- **Expected Outcome:** `RESOLVED` | **Actual Outcome:** `RESOLVED`
- **Retrieved Source Files:** `None`
- **Final Answer:** Based on Global Information Security Policy (dated 2022-01-01):
• Effective Date: 2022-01-01 [1]
• Effective Date: 2025-02-01 [2]
Temporal & Provenance Note:

Provenance Note: Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sec_policy.txt' explicitly supersedes/amends: POL-SEC-2022-001, sec_policy_2022.txt. '0ffd9648_sec_policy.txt' explicitly supersedes/amends: 3222c150_sec_policy_2022.txt. 'sec_policy.txt' transitively supersedes 'sec_policy_2022.txt' along directed graph lineage: 0ffd9648_sec_policy.txt -> 3222c150_sec_policy_2022.txt via relationships [SUPERSEDES]. This resolution is based on explicit metadata, not on publication date alone.

Grounding Note: Certain unverified or improperly cited claims were omitted because their citations could not be substantiated against retrieved source passages.
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sec_policy.txt' explicitly supersedes/amends: POL-SEC-2022-001, sec_policy_2022.txt. '0ffd9648_sec_policy.txt' explicitly supersedes/amends: 3222c150_sec_policy_2022.txt. 'sec_policy.txt' transitively supersedes 'sec_policy_2022.txt' along directed graph lineage: 0ffd9648_sec_policy.txt -> 3222c150_sec_policy_2022.txt via relationships [SUPERSEDES]. Retained 2 verified claim(s); pruned 2 ungrounded or invalidly cited claim(s).
- **Ground Truth Rationale:** sec_policy_2022.txt (POL-SEC-2022-001) specifies: 'Effective Date: 2022-01-01' and 'Issue Date: 2021-12-15'.

### [PASS] AUDIT_12_ANSWERABLE_APAC_GOVERNANCE_SCOPE (Answerable Rephrased)

- **Question:** Under the corporate policy hierarchy, which geographic region is specifically subject to the provisions of amendment DG-APAC-042 rather than the unmodified global baseline?
- **Expected Outcome:** `RESOLVED` | **Actual Outcome:** `RESOLVED`
- **Retrieved Source Files:** `None`
- **Final Answer:** Based on APAC Regional Data Governance (dated November 1, 2026):
• Document Title: APAC Regional Data Governance [1]
• Scope: Regional (APAC) [1]
• Scope: Global [2]
• Data governance principles across all regions. [3]

Temporal Note: Multiple relevant documents were consulted across different dates. Under TruthGuard rules, newer publication dates are not treated as automatically overriding older provisions without explicit supersession or amendment metadata.

Provenance Note: Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sec_policy.txt' explicitly supersedes/amends: POL-SEC-2022-001, sec_policy_2022.txt. '0ffd9648_sec_policy.txt' explicitly supersedes/amends: 3222c150_sec_policy_2022.txt. '6605bf30_apac_governance.pdf' explicitly supersedes/amends: 8c126522_global_governance.txt. 'global_governance.txt' explicitly supersedes/amends: apac_governance.pdf. 'global_governance.txt' remains the governing baseline policy for global operations and regions outside 'Regional (APAC)'. Regional addendum 'apac_governance.pdf' applies only within 'Regional (APAC)' and does not invalidate the global baseline. 'sec_policy.txt' transitively supersedes 'sec_policy_2022.txt' along directed graph lineage: 0ffd9648_sec_policy.txt -> 3222c150_sec_policy_2022.txt via relationships [SUPERSEDES]. This resolution is based on explicit metadata, not on publication date alone.
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sec_policy.txt' explicitly supersedes/amends: POL-SEC-2022-001, sec_policy_2022.txt. '0ffd9648_sec_policy.txt' explicitly supersedes/amends: 3222c150_sec_policy_2022.txt. '6605bf30_apac_governance.pdf' explicitly supersedes/amends: 8c126522_global_governance.txt. 'global_governance.txt' explicitly supersedes/amends: apac_governance.pdf. 'global_governance.txt' remains the governing baseline policy for global operations and regions outside 'Regional (APAC)'. Regional addendum 'apac_governance.pdf' applies only within 'Regional (APAC)' and does not invalidate the global baseline. 'sec_policy.txt' transitively supersedes 'sec_policy_2022.txt' along directed graph lineage: 0ffd9648_sec_policy.txt -> 3222c150_sec_policy_2022.txt via relationships [SUPERSEDES].
- **Ground Truth Rationale:** apac_governance.pdf explicitly sets 'Scope: Regional (APAC)' and amends DG-GLOBAL-001 specifically for Asia-Pacific operations.

