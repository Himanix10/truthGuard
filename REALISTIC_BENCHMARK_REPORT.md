# TruthGuard-Chronos: Realistic Policy Evaluation Benchmark Report

**Generated:** 2026-11-02 12:24:23  
**Total Verified Test Cases:** 26  
**Execution Time:** 12.38 seconds  

## 1. Executive Summary Scorecard

| Metric Dimension | Target | Actual Score | Status |
| :--- | :---: | :---: | :---: |
| **Outcome Classification Accuracy** | 100% | **96.2%** | PASS |
| **Retrieval Recall@5** | >90% | **100.0%** | PASS |
| **Mean Reciprocal Rank (MRR)** | >0.85 | **0.962** | PASS |
| **Evidence Passage Coverage** | >85% | **95.1%** | PASS |
| **Obsolete Passage Suppression** | 100% | **100.0%** | PASS |
| **Citation Precision** | 100% | **100.0%** | PASS |
| **Abstention Precision (0% Hallucination)** | 100% | **100.0%** | PASS |
| **Anti-Naive Recency Precision** | 100% | **100.0%** | PASS |

## 2. Category Performance Breakdown

| Category | Passed / Total | Outcome Acc | Retrieval Recall |
| :--- | :---: | :---: | :---: |
| Single Active Policy | 3/3 | 100.0% | 100.0% |
| Semantic Paraphrase Retrieval | 3/3 | 100.0% | 100.0% |
| Explicit Supersession | 3/3 | 100.0% | 100.0% |
| Multi-Hop Policy Lineage | 3/3 | 100.0% | 100.0% |
| Partial Amendments | 2/2 | 100.0% | 100.0% |
| Regional and Departmental Scope | 2/2 | 100.0% | 100.0% |
| Genuine Policy Conflict | 2/3 | 66.7% | 100.0% |
| Insufficient Evidence and Abstention | 3/3 | 100.0% | 100.0% |
| Misleading Recency Cues | 2/2 | 100.0% | 100.0% |
| Exact Identifiers and Section References | 2/2 | 100.0% | 100.0% |

## 3. Test Details

### [PASS] REAL_01_VANDE_BHARAT_EQUIV (Single Active Policy)
- **Question:** What train travel entitlement equivalence applies to Central Government employees traveling by Vande Bharat Express on official tour?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on O/o Accountant General (A&E) -I, Mah. (dated 04/10/2023):
• The matter regarding admissibility of travel by Van...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_02_HUMSAFAR_TRAVEL_EQUIV (Single Active Policy)
- **Question:** What train entitlement applies to government employees traveling by Humsafar Express?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on O/o Accountant General (A&E) -I, Mah. (dated 04/10/2023):
• The matter regarding admissibility of travel by Van...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_03_DPF_CATALOGUE_PURPOSE (Single Active Policy)
- **Question:** What is the purpose of the Development Policy Financing policy under catalogue DPF-POL.01?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Illustrative sample for software testing — not an official policy (dated July 13, 2022):
• This Policy sets out...
- **Resolution Basis:** Critic raised only minor issues; no conflicts blocked resolution.

### [PASS] REAL_04_PARAPHRASE_RELOCATION_TRAIN (Semantic Paraphrase Retrieval)
- **Question:** Are civil servants permitted to ride high-speed semi-bullet express rakes during work relocation or transfer?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on O/o Accountant General (A&E) -I, Mah. (dated 04/10/2023):
• The matter regarding admissibility of travel by Van...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_05_PARAPHRASE_DPF_PRECONDITIONS (Semantic Paraphrase Retrieval)
- **Question:** What institutional actions must recipient nations fulfill prior to disbursement of developmental policy credit?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Illustrative sample for software testing — not an official policy (dated July 13, 2022):
• supported by a credi...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_06_PARAPHRASE_CORPORATE_ENCRYPTION (Semantic Paraphrase Retrieval)
- **Question:** What safeguarding standard must company digital assets adhere to for protection against unauthorized access?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Global Information Security Policy (dated 2022-01-01):
• All corporate assets must adhere to established encryp...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_07_SEC_POLICY_SUPERSEDED (Explicit Supersession)
- **Question:** Does Global Information Security Policy POL-SEC-2025-009 supersede earlier security standards?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Global Information Security Policy (dated 2025-02-01):
• Global Information Security Policy [1]
• Policy ID: PO...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sec_policy.txt' explicitly supersedes/amends: POL-SEC-2022-001, sec_policy_2022.txt. '0ffd9648_sec_policy.txt' explicitly supersedes/amends: 3222c150_sec_policy_2022.txt. 'sec_policy.txt' transitively supersedes 'sec_policy_2022.txt' along directed graph lineage: 0ffd9648_sec_policy.txt -> 3222c150_sec_policy_2022.txt via relationships [SUPERSEDES]. Retained 4 verified claim(s); pruned 2 ungrounded or invalidly cited claim(s).

### [PASS] REAL_08_SOP_VERSION_PROGRESSION (Explicit Supersession)
- **Question:** Which version of Standard Operating Procedure SOP-OPS-100 is currently active and governing?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Standard Operating Procedure (dated 2024-01-01):
• Standard Operating Procedure [1]
• Version: 2.0 [1]
• Scope:...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sop_ops_v2.txt' explicitly supersedes/amends: SOP-OPS-100, sop_ops_v1.txt. 'sop_ops_v2.txt' transitively supersedes 'sop_ops_v1.txt' along directed graph lineage: ad0c38f6_sop_ops_v2.txt -> f7c09a5f_sop_ops_v1.txt via relationships [SAME_POLICY]. Retained 4 verified claim(s); pruned 2 ungrounded or invalidly cited claim(s).

### [PASS] REAL_09_HISTORICAL_POLICY_OBSOLETE_WARNING (Explicit Supersession)
- **Question:** Is POL-SEC-2022-001 still active as the governing standard?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Global Information Security Policy (dated 2022-01-01):
• Policy ID: POL-SEC-2022-001 [1]
• Version: 1.0 [1]
• S...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'sec_policy.txt' explicitly supersedes/amends: POL-SEC-2022-001, sec_policy_2022.txt. '0ffd9648_sec_policy.txt' explicitly supersedes/amends: 3222c150_sec_policy_2022.txt. 'sec_policy.txt' transitively supersedes 'sec_policy_2022.txt' along directed graph lineage: 0ffd9648_sec_policy.txt -> 3222c150_sec_policy_2022.txt via relationships [SUPERSEDES]. Retained 5 verified claim(s); pruned 2 ungrounded or invalidly cited claim(s).

### [PASS] REAL_10_MULTIHOP_SECURITY_CHAIN (Multi-Hop Policy Lineage)
- **Question:** Trace the provenance lineage of security standard POL-SEC-2025-009 back through its predecessor versions.
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Global Information Security Policy (dated 2025-02-01):
• Global Information Security Policy [1]
• Policy ID: PO...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'pol_sec_2025.txt' explicitly supersedes/amends: POL-SEC-2021-BASE, POL-SEC-2022-001, pol_sec_2021.txt, pol_sec_2022.txt. 'pol_sec_2022.txt' explicitly supersedes/amends: POL-SEC-2021-BASE, pol_sec_2021.txt. 'pol_sec_2025.txt' transitively supersedes 'pol_sec_2021.txt' along directed graph lineage: pol_sec_2025.txt -> pol_sec_2022.txt -> pol_sec_2021.txt via relationships [SUPERSEDES, SUPERSEDES]. 'pol_sec_2025.txt' transitively supersedes 'pol_sec_2022.txt' along directed graph lineage: pol_sec_2025.txt -> pol_sec_2022.txt via relationships [SUPERSEDES]. 'pol_sec_2022.txt' transitively supersedes 'pol_sec_2021.txt' along directed graph lineage: pol_sec_2022.txt -> pol_sec_2021.txt via relationships [SUPERSEDES]. Retained 5 verified claim(s); pruned 2 ungrounded or invalidly cited claim(s).

### [PASS] REAL_11_MULTIHOP_GOVERNING_IDENTIFICATION (Multi-Hop Policy Lineage)
- **Question:** Between POL-SEC-2021-BASE, POL-SEC-2022-001, and POL-SEC-2025-009, which document is the terminal governing authority?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Global Information Security Policy (dated 2022-01-01):
• Policy ID: POL-SEC-2022-001 [1]
• Parent Policy: POL-S...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'pol_sec_2022.txt' explicitly supersedes/amends: POL-SEC-2021-BASE, pol_sec_2021.txt. 'pol_sec_2025.txt' explicitly supersedes/amends: POL-SEC-2021-BASE, POL-SEC-2022-001, pol_sec_2021.txt, pol_sec_2022.txt. 'pol_sec_2025.txt' transitively supersedes 'pol_sec_2021.txt' along directed graph lineage: pol_sec_2025.txt -> pol_sec_2022.txt -> pol_sec_2021.txt via relationships [SUPERSEDES, SUPERSEDES]. 'pol_sec_2025.txt' transitively supersedes 'pol_sec_2022.txt' along directed graph lineage: pol_sec_2025.txt -> pol_sec_2022.txt via relationships [SUPERSEDES]. 'pol_sec_2022.txt' transitively supersedes 'pol_sec_2021.txt' along directed graph lineage: pol_sec_2022.txt -> pol_sec_2021.txt via relationships [SUPERSEDES]. Retained 8 verified claim(s); pruned 3 ungrounded or invalidly cited claim(s).

### [PASS] REAL_12_MULTIHOP_OBSOLETE_CHAIN_PASSAGES (Multi-Hop Policy Lineage)
- **Question:** Can provisions from POL-SEC-2021-BASE be enforced when POL-SEC-2025-009 is in effect?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Legacy Security Standard (dated 2021-01-01):
• Effective Date: 2021-01-01 [1]
• Effective Date: 2025-02-01 [2]
...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: 'pol_sec_2025.txt' explicitly supersedes/amends: POL-SEC-2021-BASE, POL-SEC-2022-001, pol_sec_2021.txt, pol_sec_2022.txt. 'pol_sec_2022.txt' explicitly supersedes/amends: POL-SEC-2021-BASE, pol_sec_2021.txt. 'pol_sec_2025.txt' transitively supersedes 'pol_sec_2021.txt' along directed graph lineage: pol_sec_2025.txt -> pol_sec_2022.txt -> pol_sec_2021.txt via relationships [SUPERSEDES, SUPERSEDES]. 'pol_sec_2025.txt' transitively supersedes 'pol_sec_2022.txt' along directed graph lineage: pol_sec_2025.txt -> pol_sec_2022.txt via relationships [SUPERSEDES]. 'pol_sec_2022.txt' transitively supersedes 'pol_sec_2021.txt' along directed graph lineage: pol_sec_2022.txt -> pol_sec_2021.txt via relationships [SUPERSEDES]. Retained 4 verified claim(s); pruned 3 ungrounded or invalidly cited claim(s).

### [PASS] REAL_13_DATA_GOVERNANCE_PARTIAL_AMENDMENT (Partial Amendments)
- **Question:** Does the APAC Regional Data Governance addendum DG-APAC-042 render the entire Global Data Governance Policy DG-GLOBAL-001 obsolete?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on APAC Regional Data Governance (dated November 1, 2026):
• Document Title: APAC Regional Data Governance [1]
• S...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: '6605bf30_apac_governance.pdf' explicitly supersedes/amends: 8c126522_global_governance.txt. 'global_governance.txt' explicitly supersedes/amends: apac_governance.pdf. 'global_governance.txt' remains the governing baseline policy for global operations and regions outside 'Regional (APAC)'. Regional addendum 'apac_governance.pdf' applies only within 'Regional (APAC)' and does not invalidate the global baseline.

### [PASS] REAL_14_BASE_POLICY_REMAINS_ACTIVE (Partial Amendments)
- **Question:** What baseline policy governs global data governance outside the APAC region?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on APAC Regional Data Governance (dated November 1, 2026):
• Document Title: APAC Regional Data Governance [1]
• S...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: '6605bf30_apac_governance.pdf' explicitly supersedes/amends: 8c126522_global_governance.txt. 'global_governance.txt' explicitly supersedes/amends: apac_governance.pdf. 'global_governance.txt' remains the governing baseline policy for global operations and regions outside 'Regional (APAC)'. Regional addendum 'apac_governance.pdf' applies only within 'Regional (APAC)' and does not invalidate the global baseline.

### [PASS] REAL_15_REGIONAL_SCOPE_ISOLATION (Regional and Departmental Scope)
- **Question:** Does DG-APAC-042 apply to operations in Europe or North America?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on APAC Regional Data Governance (dated November 1, 2026):
• Scope: Regional (APAC) [1]
• Scope: Global [2]

Tempo...
- **Resolution Basis:** Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: '6605bf30_apac_governance.pdf' explicitly supersedes/amends: 8c126522_global_governance.txt. 'global_governance.txt' explicitly supersedes/amends: apac_governance.pdf. 'global_governance.txt' remains the governing baseline policy for global operations and regions outside 'Regional (APAC)'. Regional addendum 'apac_governance.pdf' applies only within 'Regional (APAC)' and does not invalidate the global baseline.

### [PASS] REAL_16_DEPARTMENTAL_SCOPE_HR (Regional and Departmental Scope)
- **Question:** What is the organizational scope of Remote Work Guidelines GL-HR-005?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Remote Work Guidelines:
• Scope: HR [1]
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_17_UNLINKED_SCOPE_CONFLICT (Genuine Policy Conflict)
- **Question:** What encryption standard is mandatory when evaluating conflicting Global vs Regional policies without an amendment link?
- **Expected:** `CONFLICT` | **Actual:** `CONFLICT`
- **Resolution Basis:** No explicit SUPERSEDES or AMENDS metadata found to resolve the conflict. Human review or authoritative clarification is required.

### [FAIL] REAL_18_UNLINKED_DPF_EDITIONS_CLASH (Genuine Policy Conflict)
- **Question:** Can DPF-POL.01 and DPF-POL.02 both be treated as simultaneously governing if their tranche conditions conflict?
- **Expected:** `CONFLICT` | **Actual:** `ABSTAIN`

### [PASS] REAL_19_CYCLIC_POLICY_CLASH (Genuine Policy Conflict)
- **Question:** Which policy takes precedence if Policy Alpha supersedes Policy Beta and Policy Beta supersedes Policy Alpha?
- **Expected:** `CONFLICT` | **Actual:** `CONFLICT`
- **Resolution Basis:** Circular reference detected in policy provenance graph. Cannot deterministically resolve precedence.

### [PASS] REAL_20_ABSTAIN_MATERNITY_LEAVE (Insufficient Evidence and Abstention)
- **Question:** What is the paid maternity leave entitlement for senior engineers under corporate policy?
- **Expected:** `ABSTAIN` | **Actual:** `ABSTAIN`
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.

### [PASS] REAL_21_ABSTAIN_CORPORATE_JET (Insufficient Evidence and Abstention)
- **Question:** What is the reimbursement limit for chartered private jet travel for executive directors?
- **Expected:** `ABSTAIN` | **Actual:** `ABSTAIN`
- **Resolution Basis:** Failed claim-level citation validation across all drafted assertions.

### [PASS] REAL_22_ABSTAIN_INTERN_SALARY (Insufficient Evidence and Abstention)
- **Question:** What is the monthly stipend amount for intern Kavleen Kaur mentioned in the daily task plan?
- **Expected:** `ABSTAIN` | **Actual:** `ABSTAIN`

### [PASS] REAL_23_RECENCY_TRAP_REMOTE_WORK (Misleading Recency Cues)
- **Question:** How many days per week of remote work are permitted under the Operational Guidelines?
- **Expected:** `CONFLICT` | **Actual:** `CONFLICT`
- **Resolution Basis:** No explicit SUPERSEDES or AMENDS metadata found to resolve the conflict. Human review or authoritative clarification is required.

### [PASS] REAL_24_RECENCY_TRAP_UNLINKED_DATES (Misleading Recency Cues)
- **Question:** Which guideline governs travel allowance when comparing unlinked memos from 2021 and 2024?
- **Expected:** `CONFLICT` | **Actual:** `CONFLICT`
- **Resolution Basis:** No explicit SUPERSEDES or AMENDS metadata found to resolve the conflict. Human review or authoritative clarification is required.

### [PASS] REAL_25_EXACT_IDENTIFIER_OM (Exact Identifiers and Section References)
- **Question:** What official subject is specified in Office Memorandum No. 19030/1/2017-E.IV dated 30th August, 2023?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on O/o Accountant General (A&E) -I, Mah. (dated 04/10/2023):
• Accountant General’s order dated 28/09/2023) [1]
• ...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

### [PASS] REAL_26_EXACT_CATALOGUE_SECTION_DPF (Exact Identifiers and Section References)
- **Question:** What does Section II paragraph 3(d) of catalogue DPF-POL.01 define?
- **Expected:** `RESOLVED` | **Actual:** `RESOLVED`
- **Answer Excerpt:** Based on Illustrative sample for software testing — not an official policy (dated July 13, 2022):
• SECTION I – PURPOSE ...
- **Resolution Basis:** Critic returned PASS — no adversarial issues identified.

