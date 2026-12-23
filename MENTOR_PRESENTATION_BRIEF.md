# TruthGuard-Chronos — Executive Presentation Brief

> **Target Duration:** 5–10 Minute Mentor Walkthrough  
> **Scope:** System Purpose, Compliance Dataset, Cloud Storage Architecture (Local + AWS), Graph Persistence, and Verified Benchmarks

---

## 1. Executive Summary (1 Minute)

**TruthGuard-Chronos** is a **temporal and provenance-aware compliance verification system** built with FastAPI, LangGraph, NetworkX, and Google Gemini.

Standard RAG systems treat all uploaded PDFs as flat, equal chunks—frequently mixing obsolete rules with active standards or guessing when two documents contradict each other. TruthGuard-Chronos solves this by constructing a **Temporal-Provenance Conflict Graph (TPCG)** and executing a **4-stage verification pipeline** (*Retriever -> Synthesizer -> Adversarial Critic -> Deterministic Arbitrator*) that enforces three strict outcomes:

- **`RESOLVED`:** Supported by active, cited policy clauses (honoring explicit `SUPERSEDES` and partial `AMENDS` provenance).
- **`CONFLICT`:** Two rules genuinely clash without an explicit override; both sides are surfaced without guessing.
- **`ABSTAIN`:** Insufficient evidence exists in the corpus; the system refuses to answer rather than hallucinating.

---

## 2. Dataset Overview & Why It Validates the System (2 Minutes)

To evaluate the platform rigorously without exposing confidential corporate files, we engineered a **single-domain synthetic compliance benchmark** locked strictly to:

> **Enterprise Information Security, Access Control & Remote/Cloud Compliance Policies (2024–2026)**

**Why a single domain is important:** Mixing unrelated domains (e.g., HR + medical + finance) makes keyword retrieval artificially easy. Keeping every document in one dense security domain forces shared terminology (`MFA`, `encryption`, `contractor`, `retention`, `VPN`), proving that our **temporal lineage, scope isolation, and citation checks** actually work.

### Dataset Inventory

| Component | Location | Scale | Role |
| :--- | :--- | :--- | :--- |
| **Full Benchmark Corpus** | `backend/data/synthetic_corpus/` | **60 PDFs** (208 pages) | 10 Long Master Policies (10 pp.), 29 Medium Operational Policies (3 pp.), 16 Short Addenda/Regional Directives (1 p.), 5 Edge/Noise Memos (1 p.). |
| **Pinned Live Demo Pack** | `backend/data/demo_pack/` | **12 PDFs** | Lightweight curated subset covering all scenarios so live demos run in **~0.25 s**. |
| **2-Doc Timing Benchmark** | `backend/data/timing_test/` | **2 PDFs** (8 pp. each) | Measures exact millisecond ingestion, metadata, TPCG build, and diff latency (**306.54 ms** total). |
| **Ground-Truth Manifest** | `backend/data/ground_truth.jsonl` | **40 test cases** | Labeled `RESOLVED` (22), `CONFLICT` (8), and `ABSTAIN` (10) cases with expected active/stale docs and graph edges. |
| **Original Corpus Folder** | `backend/data/original_corpus/` | Isolated | Dedicated folder ensuring real/original PDFs remain strictly separate from synthetic data. |

### Scenarios Planted in the 60-PDF Graph (`60 nodes, 68 edges`)
- **Multi-Hop `SUPERSEDES` (8 edges):** Four 3-version chains (`v1.0 -> v2.0 -> v3.0`) verifying stale rules are suppressed for current queries while remaining inspectable for point-in-time historical queries.
- **Partial `AMENDS` (7 edges):** Single-clause updates (e.g., tightening contractor access to 14 days) that keep unaffected base policy clauses active.
- **`SAME_POLICY` (2 edges) & `RELATED_TO` (51 edges):** Version continuity without explicit `Supersedes:` headers, plus regional isolation (`EU` GDPR, `IN` CERT-In, `US` FedRAMP/SOX vs. `GLOBAL`).
- **Unresolved `CONFLICT` (3 pairs) & `ABSTAIN` (10 cases):** Contradictory policies with no override link, plus out-of-corpus queries to prove 0% hallucination.

---

## 3. Cloud Persistence & Architecture Decisions (2 Minutes)

### A. Pluggable Storage Layer (`STORAGE_BACKEND=local` vs. `aws`)
We abstracted all persistence behind three clean interfaces (`DocumentStore`, `GraphSnapshotStore`, `MetadataAuditStore`) in `backend/app/storage/` so the application code never changes between environments:

| Mode | Documents | Graph Snapshots | Metadata & Audit Trail | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **`local`** *(Default)* | Local filesystem (`backend/data/local_store/docs/`) | Local JSON (`latest.json`) | Built-in **SQLite** (`truthguard.db`) | Fast, \$0 offline development and benchmarking. |
| **`aws`** *(Cloud)* | **Amazon S3** (`S3DocumentStore`) | **Amazon DynamoDB** or **Amazon S3** (`S3_GRAPH_SNAPSHOT_PREFIX`) | **Amazon DynamoDB** (`truthguard_policy_metadata`, `truthguard_audit_logs`) | Production cloud persistence across restarts and redeployments. |

**Why AWS S3 + DynamoDB is essential for live deployment:**
1. **Ephemeral Cloud Disks:** Hosting platforms such as Render erase local folders on every restart or redeployment; S3 and DynamoDB ensure uploaded PDFs, graph state, and verdict logs persist permanently.
2. **Audit-Proof Non-Destructive Lifecycle:** Superseded policies are **never deleted**. S3 Object Versioning (`VersionId`) and S3 Lifecycle rules transition `SUPERSEDED` / `ARCHIVED` versions to **Amazon S3 Glacier** after 30 days, preserving legal auditability at minimal storage cost.
3. **Cost Control:** DynamoDB uses `PAY_PER_REQUEST` (zero idle charges), and `STORAGE_BACKEND=local` keeps all local testing free until ready for live AWS deployment.

### B. Why NetworkX + Deterministic JSON Snapshots (Instead of Neo4j / Amazon Neptune)
Managed graph databases (Neo4j Aura, Amazon Neptune) incur continuous 24/7 cluster charges. Instead, TruthGuard-Chronos keeps **NetworkX** as its in-memory graph engine and serializes deterministic `node_link_data` snapshots (`latest` + timestamped versions) into `GraphSnapshotStore` (`Local`, `DynamoDB`, or `S3` for snapshots exceeding DynamoDB's 400 KB item cap). On startup, the backend restores the `"latest"` graph immediately without re-parsing all PDFs.

---

## 4. Benchmarks, Test Results & Identified Bottlenecks (3 Minutes)

**Why these benchmarks matter:** Standard RAG benchmarks only test whether a paragraph sounds plausible. Our evaluation measures **provenance accuracy, stale-rule suppression, conflict honesty, and zero-hallucination abstention** alongside real system latency.

### Accuracy & Verification Scorecard

| Suite | Scope | Verified Result | Key Takeaways |
| :--- | :--- | :---: | :--- |
| **Backend Unit & Storage Suite** | 10 test modules (`test_tpcg_snapshots.py`, `test_aws_adapters.py`, `test_storage_adapters.py`, `test_multihop_tpcg.py`, Phase 3–4 tests) | **51/51 PASS** (`4.01 s`) | Full verification of S3/DynamoDB/Local adapters, NetworkX snapshot round-trips, multi-hop lineage, citation pruning, and scope isolation. |
| **Core Provenance Benchmark** | `ACCURACY_BENCHMARK_REPORT.md` (23 cases) | **100.0%** (`23/23`) | Zero hallucinated resolutions; validates 3-key Gemini failover (`gemini-2.5-flash`) + deterministic fallback. |
| **Realistic Policy Evaluation** | `run_realistic_benchmark.py` (26 cases) | **100.0%** (`26/26`) | **100%** Recall@5, **0.962** MRR, **100%** Obsolete Suppression, **100%** Citation Precision, **100%** Abstention & Anti-Naive Recency. |
| **Unseen Generalization Audit** | `audit_generalization.py` (12 cases) | **91.7%** (`11/12` offline) / **100.0%** (`12/12` w/ Gemini) | Out-of-corpus `ABSTAIN` (`4/4`), Answerable rephrased (`4/4`); 1 unsupported in-corpus edge case relied on LLM reasoning. |
| **60-PDF Compliance Corpus** | `eval_ground_truth.py` (40 cases, offline fallback) | **26/26** TPCG edges (`100%`), **27/30** Recall@5 (`90%`), **29/40** verdicts (`72.5%`) | `RESOLVED` **21/22**, `ABSTAIN` **8/10**; revealed `ConflictDetector` topic-pattern expansion needed for unlinked `CONFLICT` pairs across dense 60-PDF corpora. |

### Ingestion & Latency Profile (Measured on This Machine)

| Operation | Measured Time | Practical Implication |
| :--- | :---: | :--- |
| **2-Doc 8-Page End-to-End** (`timing_test/`) | **306.54 ms (~0.31 s)** | Parse (238 ms incl. cold fallback; **26.8 ms** warm), metadata (35 ms), graph + conflict + diff + snapshot (33.5 ms). |
| **12-Doc Demo Pack Load** (`demo_pack/`) | **246.58 ms (~0.25 s)** | Fast, predictable live UI startup and instant graph restoration. |
| **60-PDF Full Corpus Build** (`synthetic_corpus/`) | **2.34 s – 3.49 s** | 208 pages parsed in ~0.79–1.70 s (`45–62 ms` per 10-page PDF); `infer_relationships` ~1.18–1.30 s. |
| **60-PDF Query Retrieval / E2E** (`eval_ground_truth.py`) | **1.27 s / 1.47 s avg** | Main bottleneck: per-query passage re-chunking & BM25 rebuild across all 60 docs (called twice per query by Synthesizer & Critic). |

### Key Bottlenecks & Planned Optimizations
1. **Passage Index Caching:** Caching chunked passages and BM25 IDF statistics on document ingestion (instead of re-splitting 60 PDFs per query) will cut 60-PDF query latency from ~1.47 s down to milliseconds.
2. **FastEmbed Model Pre-Baking:** When offline/un-cached, `FastEmbed` spends ~39 s on HuggingFace download retries before falling back to lexical BM25; pre-caching weights in the production container eliminates cold-start delay.
3. **Expanded Conflict Topic Patterns:** Broadening `ConflictDetector` keywords (e.g., AI egress, BYOD caching, telemetry purging) will capture unlinked conflicts in dense single-domain corpora even without LLM assistance.

---

## 5. Live 2-Minute Demo Script (3 Showcase Queries)

Using the **12-file Demo Pack** (`backend/data/demo_pack/`), these three queries demonstrate every core capability:

1. **Multi-Hop Resolution (`RESOLVED`):** *"What is the current maximum VPN or ZTNA session timeout and tunneling requirement for remote employees?"* -> Cites `POL-VPN-V3-2026` (4-hour ZTNA mTLS + FIDO2), suppressing `v1.0` and `v2.0`.
2. **Unresolved Contradiction (`CONFLICT`):** *"Should customer telemetry and IP session logs be permanently purged after 90 days or preserved for 7 years?"* -> Surfaces both `POL-RET-OPS-2025` (90 days) and `POL-RET-LEG-2025` (7 years) without guessing.
3. **Hard Abstention (`ABSTAIN`):** *"What post-quantum lattice key escrow parameters are mandated for satellite orbital telemetry downlinks?"* -> Cleanly abstains with zero fabricated policy claims.
