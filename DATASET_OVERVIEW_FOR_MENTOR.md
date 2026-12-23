# TruthGuard-Chronos — Dataset Overview & Evaluation Guide

> **Purpose:** A clear, presentation-ready overview of the compliance dataset built for **TruthGuard-Chronos**—what the dataset contains, how it is organized, and why it is designed to test every layer of the system end-to-end.

---

## 1. The 30-Second Summary

TruthGuard-Chronos is a **temporal and provenance-aware policy verification system**. Unlike standard RAG chatbots that treat all uploaded PDFs equally—often mixing up outdated rules with current ones—TruthGuard-Chronos tracks **which policy replaced which, which addendum modified only one clause, which rules apply only to a specific region, and when two rules genuinely contradict each other**.

To test all of these behaviors realistically without leaking sensitive corporate files, we built a **self-contained, single-domain PDF benchmark dataset** in:

- **Domain:** *Enterprise Information Security, Access Control & Remote/Cloud Compliance Policies* (2024–2026)
- **Scale:** **60 realistic PDF documents (208 total pages)** + **40 labeled ground-truth test cases** + a **12-file Demo Pack** + a **2-document 8-page latency benchmark set**
- **Strict Separation:** Synthetic test data is stored completely separately from any real/original PDFs.

---

## 2. What Domain Is the Dataset From?

The entire dataset is locked strictly to **one realistic enterprise domain**:

> **Enterprise Information Security, Access Control & Remote/Cloud Compliance Policies (2024–2026)**

Specifically, the policies mirror real-world corporate governance documents aligned with **ISO/IEC 27001:2022**, **NIST SP 800-53 / SP 800-207 (Zero Trust)**, **SOC 2 Type II**, and regional regulations (**EU GDPR**, **India CERT-In & DPDP**, **US FedRAMP & SOX**). Subtopics include:

- **Identity, Authentication & Access Control:** MFA (SMS OTP vs. FIDO2/WebAuthn), RBAC/ABAC, PAM break-glass custody, and contractor access windows.
- **Remote & Cloud Security:** IPSec VPN vs. Zero-Trust Network Access (ZTNA), ephemeral OIDC/STS workload identity, Kubernetes admission controls, and cloud storage encryption (CMK).
- **Cryptography, Endpoint & Vulnerability SLAs:** TLS 1.3 cipher suites, workstation screen-lock & USB controls, CISA KEV patching windows, and SIEM audit logging / telemetry retention.

**Why lock to a single domain?** If a test dataset mixes unrelated topics (e.g., cooking recipes + HR leave + medical rules), simple keyword search looks artificially accurate. By keeping all 60 documents inside **one dense security & cloud compliance domain**, documents naturally share vocabulary (`MFA`, `encryption`, `access`, `retention`, `contractor`), forcing TruthGuard-Chronos's **temporal graph, scope isolation, and citation verification** to do real work.

---

## 3. How We Curated & Engineered This Dataset

Because real corporate security policies are confidential—and public PDFs rarely contain clean multi-hop version chains, controlled partial amendments, and known ground-truth answers—we **programmatically curated** a deterministic benchmark corpus in four deliberate steps:

1. **Designed Controlled Policy Lifecycles & Edge Cases:**
   We mapped out realistic compliance scenarios across 2024–2026: 10-page master standards, four 3-step `v1.0 -> v2.0 -> v3.0` replacement chains, 7 single-clause amendments, 2 unlinked `SAME_POLICY` pairs, 6 regional directives (`EU`, `IN`, `US`), 3 direct policy contradictions (without precedence links), and 5 noisy/unstructured memos.
2. **Generated Authentic Multi-Page PDFs Deterministically:**
   Using custom Python generators (`backend/data_gen/generate_compliance_corpus.py` and `backend/data_gen/bench_two_docs_timing.py` powered by pure-Python `fpdf2`), we rendered realistic PDFs with structured metadata blocks, numbered sections/clauses, and control tables—including varied, non-repetitive prose up to **10 pages per master policy**.
3. **Authored a Labeled Ground-Truth Manifest (`ground_truth.jsonl`):**
   We paired the corpus with **40 test cases** explicitly labeling `expected_verdict`, `expected_active_docs`, `forbidden_stale_docs`, `as_of_date`, `scope`, and `expected_edges` so accuracy and stale-citation leakage can be measured objectively.
4. **Separated Real, Demo, Benchmark, and Synthetic Data:**
   We kept `backend/data/original_corpus/` strictly isolated for real/original PDFs and pinned a representative **12-file Demo Pack** (`backend/data/demo_pack/`) so live UI demos stay fast and predictable.

---

## 4. Dataset Architecture & Folder Layout

| Dataset Component | Location | Size | Purpose |
| :--- | :--- | :--- | :--- |
| **Full Synthetic Benchmark Corpus** | `backend/data/synthetic_corpus/` | **60 PDFs** (208 pages) | Stress-tests full retrieval, multi-hop graph lineage, conflict detection, and abstention across a realistic enterprise library. |
| **Pinned Live Demo Pack** | `backend/data/demo_pack/` | **12 PDFs** | Curated lightweight subset covering every scenario so live web demos run fast and predictably. |
| **2-Doc Timing Benchmark Set** | `backend/data/timing_test/` | **2 PDFs** (8 pages each) | Measures exact millisecond latency for PDF parsing, metadata extraction, TPCG graph building, and diffing. |
| **Ground-Truth Test Manifest** | `backend/data/ground_truth.jsonl` | **40 test cases** | Automated benchmark with expected verdicts (`RESOLVED`, `CONFLICT`, `ABSTAIN`), active docs, stale docs, and graph edges. |
| **Corpus Summary Report** | `backend/data/corpus_summary.json` | 1 JSON file | Machine-readable audit of page counts, tier breakdown, and TPCG graph edge statistics. |
| **Original / Real Corpus Folder** | `backend/data/original_corpus/` | Isolated | Dedicated clean folder for real-world/original PDFs so synthetic files never mix with production or original uploads. |

---

## 5. What Is Inside the 60-Document Corpus?

Every document is locked to **one cohesive domain** (Information Security, IAM, Cloud Governance, Remote/Zero-Trust Access, Cryptography, Audit Logging, Endpoint Hardening, Incident Response, and Vendor Risk) and rendered as an authentic multi-section PDF with numbered clauses, control tables, and metadata headers (`Policy ID`, `Version`, `Effective Date`, `Scope`, and optional `Supersedes` / `Amends` / `Related Policy References`).

| Document Tier | Count | Pages Each | What It Represents |
| :--- | :---: | :---: | :--- |
| **Long Master Policies** | **10** | **10 pages** | Comprehensive enterprise baseline standards (e.g., *Enterprise Information Security Policy*, *IAM Standard*, *Cloud & Data Governance*, *Incident Response*, *Cryptography & Key Management*, *Audit & Logging*). Tests long-document chunking and retrieval precision. |
| **Medium Operational Policies** | **29** | **3 pages** | Versioned standards (`v1.0 -> v2.0 -> v3.0`) across 2024–2026, continuous policy updates sharing the same ID, cross-referenced standards, and unresolved conflicting policy pairs. |
| **Short Addenda & Regional Directives** | **16** | **1 page** | Targeted `AMENDS` addenda (changing one specific clause while leaving the rest of the base policy valid), regional rules (`EU`, `IN`, `US`), and architectural advisories. |
| **Realistic Edge / Noise Documents** | **5** | **1 page** | Messy real-world files—informal engineering memos, draft checklists, FAQs, and meeting notes with missing version numbers or non-ISO dates (`14th March, 2025`, `Q2 2024`, `05/04/2025`) to test parser resilience. |
| **Total** | **60** | **208 pages** | **Full single-domain compliance ecosystem** |

---

## 6. How Long Does It Take to Parse & Build the Graph?

All timings below were **measured directly on this machine** using TruthGuard-Chronos's actual ingestion pipeline (`pdf_extractor.py` using pure-Python `pypdf` fallback, `metadata_extractor.py`, and `tpcg.py` NetworkX graph construction):

| Dataset Subset | Volume | PDF Parsing | Metadata Extraction | TPCG Graph Conversion | Total Time |
| :--- | :--- | ---: | ---: | ---: | ---: |
| **2-Doc 8-Page Benchmark** (`timing_test/`) | 2 PDFs (16 pages, 35,767 chars) | 237.95 ms *(26.78 ms warm)* | 35.11 ms | 33.48 ms *(incl. conflict + diff + JSON)* | **306.54 ms (~0.31 s)** |
| **Pinned Live Demo Pack** (`demo_pack/`) | 12 PDFs (82,906 chars) | 164.34 ms *(313.87 ms cold)* | 55.52 ms | 26.72 ms *(12 nodes, 7 edges)* | **246.58 ms (~0.25 s)** |
| **Full Benchmark Corpus** (`synthetic_corpus/`) | 60 PDFs (208 pages, 427,058 chars) | 793.21 ms | 366.83 ms | 1,182.33 ms *(60 nodes, 68 edges)* | **2,342.38 ms (~2.34 s)** |

> **Key Takeaway:** Parsing all **60 PDFs (208 pages)** and building the complete 60-node, 68-edge Temporal-Provenance Conflict Graph takes **~2.34 seconds total** (~0.79 s for PDF text extraction), while the **12-file Demo Pack** loads in **~0.25 seconds**—making live demos fast and full-corpus benchmarks repeatable.

---

## 7. Why This Dataset Is Ideal for Testing the Whole Project

Each part of the TruthGuard-Chronos architecture is directly exercised by deliberate scenarios planted in the dataset:

### A. Document Ingestion & Fallback Metadata Parsing (`pdf_extractor.py`, `metadata_extractor.py`)
- **Clean + Messy Inputs:** 55 structured policies verify exact extraction of IDs, dates, versions, scopes, and parent references, while the **5 edge/noise documents** prove the parser does not crash when headers are missing or date formats are unconventional.
- **Scale & Speed Validation:** Both the 2-doc 8-page timing test and the 60-doc 208-page corpus verify sub-second to ~2.3-second ingestion without relying on external OCR services.

### B. Temporal-Provenance Conflict Graph (`tpcg.py` via NetworkX)
Running `TemporalProvenanceConflictGraph` over all 60 PDFs produces **60 nodes and 68 verified relationship edges**:

| TPCG Relationship | Edges Found | Concrete Example in Corpus | What It Proves |
| :--- | :---: | :--- | :--- |
| **`SUPERSEDES`** | **8** | `POL-VPN-V3-2026` -> `POL-VPN-V2-2025` -> `POL-VPN-V1-2024` | Multi-hop chains (4 separate 3-version chains across VPN, MFA, Cloud Secrets, and Patch SLAs) ensure stale v1/v2 rules are flagged and never treated as currently active—while still supporting historical *"as of 2024"* queries. |
| **`AMENDS`** | **7** | `ADD-TPRM-2026-01` -> `POL-TPRM-2026-01` | Partial amendments update only one rule (e.g., shrinking contractor access from 90 days to **14 days**) while keeping unaffected base clauses (SOC 2, NDA, VDI isolation) active. |
| **`SAME_POLICY`** | **2** | `POL-BCK-STD-01` (`v2.0` -> `v1.0`), `POL-K8S-STD-02` (`v2.0` -> `v1.0`) | Detects chronological continuity when two versions share a Policy ID without an explicit `Supersedes:` tag. |
| **`RELATED_TO`** | **51** | `DIR-EU-2026-01` -> `POL-CLD-2026-01` | Links cross-referenced policies and regional directives without falsely marking base policies obsolete. |

### C. Conflict Detection & Side-by-Side Comparison (`conflict_detector.py`, `comparator.py`)
- **Unresolved Conflicts:** 3 realistic pairs (6 PDFs) have overlapping scopes and dates with **contradictory rules and no `SUPERSEDES` / `AMENDS` link**—for example:
  - *Operations (`POL-RET-OPS-2025`)* requires **purging customer telemetry after 90 days**, while *Legal (`POL-RET-LEG-2025`)* mandates **retaining it for 7 years**.
  - *IT (`POL-BYOD-IT-2025`)* allows **email caching on personal phones**, while *Security (`POL-BYOD-SEC-2025`)* **prohibits caching and allows VDI streaming only**.
- This ensures the system **surfaces conflicts honestly** instead of guessing *"newer file = winner"*.

### D. Hybrid Retrieval & LangGraph 4-Stage Verification (`RESOLVED`, `CONFLICT`, `ABSTAIN`)
The **40 labeled test cases** in `backend/data/ground_truth.jsonl` evaluate all three final outcomes of the LangGraph pipeline (*Retriever -> Synthesizer -> Critic -> Arbitrator*):

| Expected Outcome | Test Cases | Scenario Coverage |
| :--- | :---: | :--- |
| **`RESOLVED`** | **22** | Multi-hop supersession (6), point-in-time historical queries (2), partial amendments on modified & unchanged clauses (7), `SAME_POLICY` continuity (2), regional `EU`/`IN`/`US` scope isolation (4), and long master policy lookups (1). |
| **`CONFLICT`** | **8** | Direct contradictory policy rules & side-by-side comparisons (telemetry 90d vs 7y, BYOD caching vs VDI-only, external SaaS AI coding tools vs VPC-only). |
| **`ABSTAIN`** | **10** | Out-of-corpus queries (e.g., orbital satellite telemetry retention, post-quantum lattice escrow, subsea cable taps, autonomous drone FAA rules) verifying **Hard Abstention without hallucination**. |

---

## 8. Showcase Scenarios Across the Corpus

Three curated scenarios demonstrate every core TruthGuard-Chronos outcome end-to-end:

1. **Direct Non-Conflicting Rule (`RESOLVED` · `Critic: PASS`):**
   > *"What is the current maximum VPN or ZTNA session timeout and tunneling requirement for remote employees?"*
   - Retrieves `POL-VPN-V3-2026` (4-hour ZTNA mTLS + FIDO2 re-verification) while suppressing stale `v1.0` (12h) and `v2.0` (8h) versions with zero conflicts.
2. **Version Conflict Resolved Internally via Original Corpus (`RESOLVED` · `SUPERSEDES`):**
   > *"Under Global Information Security Policy (POL-SEC-2025-009 vs POL-SEC-2022-001), which policy version applies to corporate assets?"*
   - Resolves `sec_policy.txt` (`POL-SEC-2025-009`, `v3.2`) over `sec_policy_2022.txt` (`POL-SEC-2022-001`, `v1.0`) from `original_corpus/` using the explicit `SUPERSEDES` edge in the TPCG graph.
3. **Unresolved Contradiction With No Follow-Up (`CONFLICT`):**
   > *"Are employees allowed to sync and cache corporate email on personal smartphones or is local caching prohibited?"*
   - Detects concurrent 2025 policies (`POL-BYOD-IT-2025` vs. `POL-BYOD-SEC-2025`) with no `SUPERSEDES` or `AMENDS` follow-up and surfaces both citations without guessing.
4. **Zero-Hallucination Guardrail (`ABSTAIN`):**
   > *"What post-quantum lattice key escrow parameters are mandated for satellite orbital telemetry downlinks?"*
   - Enforces Hard Abstention (`ABSTAIN`) when the topic does not exist in the uploaded documents.
