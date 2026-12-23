# TruthGuard-Chronos — Why & How We Use AWS (Simple Guide for Mentor)

> **Purpose:** A simple, plain-English explanation of **why we use AWS (S3 + DynamoDB)** in TruthGuard-Chronos, **how it works behind the scenes**, and **why our plug-and-play setup (`local` vs. `aws`) is the best engineering approach**.

---

## 1. The 30-Second Explanation (In Plain English)

Imagine TruthGuard-Chronos is like a **digital compliance office**:

1. **The Filing Cabinet (Amazon S3):** Where we store the actual uploaded PDF documents—neatly organized by Policy ID and version—and where older, replaced policies get moved to cheap long-term storage (*Glacier*) instead of being thrown in the trash.
2. **The Index Cards & Logbook (Amazon DynamoDB):** Where we store fast lookup details—*which version is currently active, how all documents connect in our graph, and a permanent log of every question asked and verdict given*.
3. **One Switch (`STORAGE_BACKEND`):** During coding and offline testing, we flip the switch to `local` (runs free on our laptop). When deploying to the cloud (Render + Vercel), we flip the exact same switch to `aws`—**without changing a single line of AI or API code**.

---

## 2. Why Do We Need AWS? (The Problem It Solves)

If you only save files to a normal folder on a server (like `uploads/`):

- **Problem 1 — Cloud servers forget everything on restart:** Platforms like Render use *ephemeral disks*. Every time you redeploy or the server restarts, locally saved PDFs and audit history disappear.
- **Problem 2 — Compliance requires an unbreakable paper trail:** In real legal/security compliance, if Policy v2 replaces Policy v1, **you cannot delete v1**. An auditor might ask next year: *"What was the rule on June 1, 2024?"*
- **Problem 3 — Re-reading 60+ PDFs on every server restart is slow:** Parsing every PDF from scratch whenever the server wakes up wastes CPU time and slows down the app.

**AWS solves all three problems cleanly:**
- **Amazon S3** stores the PDFs permanently and keeps every version safely archived.
- **Amazon DynamoDB** restores our pre-built policy relationship graph in milliseconds and keeps a permanent, searchable audit logbook.

---

## 3. How We Use AWS (Each Service Mapped to Its Exact Job)

### A. Amazon S3 — *The Smart Filing Cabinet (`S3DocumentStore`)*
- **What goes in it:** Every raw uploaded policy PDF/TXT file (`s3://<bucket>/policies/docs/<doc_id>/v<version>_<filename>`), tagged with its `doc_id`, `version`, `effective_date`, `scope`, SHA-256 fingerprint, and `lifecycle_state`.
- **Object Versioning (`VersionId`):** S3 automatically gives every uploaded file a unique `VersionId`. Nothing is accidentally overwritten.
- **Automatic Archival Lifecycle Rules (Never Delete History):**
  - When a newer policy supersedes an older one, TruthGuard does **not** delete the old PDF.
  - Instead, it updates the old file's status from `ACTIVE` -> `SUPERSEDED` (or `ARCHIVED`) and preserves a copy under `policies/archive/...` with an S3 Lifecycle rule that automatically moves old/superseded versions to **Amazon S3 Glacier** after 30 days (dramatically cheaper storage while staying audit-ready).

### B. Amazon DynamoDB — *The Fast Lookup Cards & Audit Logbook*
We use **3 clean serverless tables** (configured for `PAY_PER_REQUEST`, so you pay only for actual reads/writes and nothing while idle):

| DynamoDB Table | Plain-English Job | What It Stores |
| :--- | :--- | :--- |
| **`truthguard_policy_metadata`** | **Policy Index Card** | Quick lookup by `doc_id`: filename, S3 URI, version, effective date, scope (`GLOBAL`/`EU`/`IN`/`US`), SHA-256 hash, and whether it is `ACTIVE`, `SUPERSEDED`, or `ARCHIVED`. |
| **`truthguard_graph_snapshots`** *(or S3 Snapshots)* | **Instant Graph Memory** | Saves a deterministic NetworkX `node_link_data` JSON snapshot of our Temporal-Provenance Conflict Graph (`latest` + timestamped snapshots). When the backend restarts, it restores the entire graph instantly without re-parsing every PDF! For larger corpora (> 400 KB DynamoDB item cap), setting `S3_GRAPH_SNAPSHOT_PREFIX` routes snapshots to **Amazon S3** (`S3GraphSnapshotStore`) instead. |
| **`truthguard_audit_logs`** | **Permanent Compliance Logbook** | Records every document upload (`INGESTION`) and every user question verdict (`RESOLVED`, `CONFLICT`, `ABSTAIN`) with timestamps, involved `doc_ids`, and resolution reasoning—filterable by verdict (`RESOLVED` / `CONFLICT` / `ABSTAIN`). |

---

## 4. Why Our "Adapter" Design Is the Better Approach

Instead of hardcoding AWS calls everywhere in our FastAPI routes and AI agents, we built a **clean storage interface layer** (`backend/app/storage/`):

| Mode (`STORAGE_BACKEND`) | Documents | Graph Snapshots | Metadata & Audit Logs | When We Use It |
| :--- | :--- | :--- | :--- | :--- |
| **`local`** *(Zero-Config Default)* | Local folders (`backend/data/local_store/docs/`) | JSON files (`backend/data/local_store/snapshots/`) | Local SQLite DB (`truthguard.db`) | Daily coding, offline testing, running benchmarks—**100% free & instant**. |
| **`aws`** *(Cloud Mode)* | **Amazon S3** (`S3DocumentStore`) | **Amazon DynamoDB** (`DynamoDBGraphSnapshotStore`) or **Amazon S3** (`S3GraphSnapshotStore` via `S3_GRAPH_SNAPSHOT_PREFIX`) | **Amazon DynamoDB** (`DynamoDBMetadataAuditStore`) | Live cloud deployment & AWS testing (with billing/credit alerts active). |

### Why NetworkX + JSON Snapshots Instead of a Paid Graph Database (Neo4j / Amazon Neptune)?
- **Zero Extra Infrastructure Cost:** Managed graph databases like Amazon Neptune or Neo4j Aura charge 24/7 cluster/instance fees even when nobody is querying. Keeping **NetworkX** in memory and saving deterministic `node_link_data` JSON snapshots to S3/DynamoDB costs virtually **\$0** on low/moderate traffic.
- **Instant Sub-Second Cold Restores:** A 60-document compliance graph is only ~60 nodes and ~68 edges—tiny for NetworkX in RAM, and fast to serialize/restore cleanly via `TemporalProvenanceConflictGraph.persist_snapshot()` and `load_from_store()`.

### 4 Reasons Your Mentor Will Love This Architecture
1. **Zero Lock-In & Clean Separation:** The LangGraph agents (`ArbitrationAgent`, `Retriever`, `Critic`) and FastAPI endpoints (`/upload`, `/ask`, `/arbitrate`, `/graph/rebuild`) only talk to abstract interfaces (`DocumentStore`, `GraphSnapshotStore`, `MetadataAuditStore`). They don't care whether storage is SQLite on a laptop or DynamoDB in the cloud.
2. **Safe Cost Control (No Surprise AWS Bills):** During rapid development and 60-PDF benchmarking, `STORAGE_BACKEND=local` uses zero AWS credits. We only flip `STORAGE_BACKEND=aws` when testing against S3/DynamoDB or running the cloud demo.
3. **Zero-Downtime Startup & Auditability:** On startup, the backend automatically restores the `latest` TPCG snapshot (`latest.json` locally, `latest` in DynamoDB, or `snapshots/graph/latest.json` in S3), and every single `RESOLVED`, `CONFLICT`, and `ABSTAIN` decision is automatically recorded for compliance review.
4. **Fully Tested Without Needing Live Credentials in CI:** Using `backend/test_aws_adapters.py` and `backend/test_tpcg_snapshots.py` (with mocked `boto3` S3 & DynamoDB clients), we verified S3 versioning, `GLACIER` lifecycle transitions, DynamoDB `Decimal` number safety, NetworkX `node_link_data` snapshot round-trips across Local/DynamoDB/S3, and `RESOLVED`/`CONFLICT`/`ABSTAIN` audit filtering offline (**51/51 backend tests passed**).

---

## 5. How Switching Between Local & AWS Works (1 Environment Variable)

To run **locally** (default):
```env
STORAGE_BACKEND=local
```

To switch to **AWS Cloud**:
```env
STORAGE_BACKEND=aws
AWS_REGION=us-east-1
S3_POLICY_BUCKET=your-truthguard-policies-bucket
S3_GRAPH_SNAPSHOT_PREFIX=snapshots/graph
S3_ARCHIVE_STORAGE_CLASS=GLACIER
DYNAMODB_METADATA_TABLE=truthguard_policy_metadata
DYNAMODB_AUDIT_TABLE=truthguard_audit_logs
DYNAMODB_SNAPSHOTS_TABLE=truthguard_graph_snapshots
```

*(Everything else in the backend, graph engine, and frontend stays 100% identical.)*
