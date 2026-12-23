# TruthGuard-Chronos

**TruthGuard-Chronos** is a **temporal and provenance-aware compliance verification system** built with **FastAPI**, **LangGraph**, **NetworkX**, **Google Gemini**, and **Next.js 14**.

Unlike standard RAG systems that treat all retrieved PDFs as flat, equally valid chunks, TruthGuard-Chronos builds an explicit **Temporal-Provenance Conflict Graph (TPCG)** and runs a **4-stage verification pipeline** (*Retriever → Synthesizer → Critic → Arbitrator*) to enforce verifiable, audit-grade answers with three deterministic outcomes:

- **`RESOLVED`:** Supported by active, verbatim-cited clauses—resolving version conflicts internally whenever an explicit follow-up exists (`SUPERSEDES`, `AMENDS`, or strictly newer `SAME_POLICY` version).
- **`CONFLICT`:** Surfaces unresolved contradictions honestly when competing policies clash with **no authoritative follow-up** (refusing to guess via recency bias).
- **`ABSTAIN`:** Refuses to synthesize unsupported claims when evidence is missing or fails claim-level grounding checks.

---

## Core Architecture

| Layer | Technology & Module | Responsibility |
| :--- | :--- | :--- |
| **Frontend UI** | Next.js 14 + Tailwind CSS ([page.tsx](frontend/src/app/page.tsx)) | Policy upload & corpus filter, interactive SVG Provenance Graph, inline citation viewer, Side-by-Side Document Diff (`Compare Two Documents`), and read-only live `STORAGE_BACKEND` header indicator. |
| **Orchestration** | LangGraph `StateGraph` (`backend/app/agents/`) | 4-stage pipeline: `RetrieverChronoAnnotatorAgent` (FastEmbed + BM25 RRF + graph expansion), `SynthesizerAgent` (Gemini 3-key failover + deterministic fallback), `CriticAgent` + `citation_validator.py`, and `ArbitrationAgent`. |
| **Provenance Graph** | NetworkX `DiGraph` (`backend/app/graph/tpcg.py`) | Infers `SUPERSEDES`, `AMENDS`, `SAME_POLICY`, and `RELATED_TO` links; persists deterministic `node_link_data` JSON snapshots without external paid graph clusters. |
| **Conflict & Diff** | `conflict_detector.py`, `comparator.py` | Detects supersession chains, scope conflicts (`GLOBAL` vs. `EU`/`IN`/`US`), concurrent rule contradictions, and insufficient evidence. |
| **Pluggable Storage** | `backend/app/storage/` (`local` / `aws`) | Abstract `DocumentStore`, `GraphSnapshotStore`, and `MetadataAuditStore` switching via `STORAGE_BACKEND=local` (filesystem + SQLite, default) or `STORAGE_BACKEND=aws` (Amazon S3 versioning/Glacier lifecycle + Amazon DynamoDB). |

---

## Project Structure

```text
truthGuard/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint, /health telemetry, upload & arbitration endpoints
│   │   ├── gemini_client.py         # 3-key Gemini failover rotation + grounded synthesis prompt
│   │   ├── agents/                  # LangGraph 4-stage verification pipeline + claim validator
│   │   ├── graph/                   # NetworkX TPCG engine, ConflictDetector, Comparator
│   │   ├── ingestion/               # PyMuPDF / pypdf fallback extractor + metadata parser
│   │   └── storage/                 # Storage interfaces, Local/SQLite adapters, AWS S3/DynamoDB adapters
│   ├── data/
│   │   ├── synthetic_corpus/        # 60 single-domain compliance PDFs (208 pages, 4 tiers)
│   │   ├── demo_pack/               # Pinned 12-PDF subset for fast predictable demos
│   │   ├── original_corpus/         # Isolated real/original test PDFs & policies
│   │   ├── timing_test/             # Two 8-page PDFs for deterministic ingestion/graph timing
│   │   ├── ground_truth.jsonl       # 40 labeled benchmark cases (RESOLVED / CONFLICT / ABSTAIN)
│   │   └── corpus_summary.json      # Corpus & graph verification summary
│   ├── data_gen/                    # Corpus generator, timing benchmark & ground-truth evaluator
│   └── test_*.py                    # Unit, storage, AWS-mocked, snapshot, multi-hop & adversarial suites
├── frontend/
│   └── src/app/                     # Next.js App Router UI
├── DATASET_OVERVIEW_FOR_MENTOR.md   # Dataset composition, curation methodology & timing guide
├── BENCHMARKS_AND_TEST_RESULTS_FOR_MENTOR.md  # Accuracy, adversarial & latency scorecard
└── AWS_ARCHITECTURE_FOR_MENTOR.md   # Local vs. AWS S3/DynamoDB persistence & NetworkX design
```

---

## Quick Start

### 1. Backend (FastAPI + LangGraph)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env   # Add your Gemini API key(s); STORAGE_BACKEND defaults to "local"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

> **Windows Tip:** Running `python -m uvicorn ...` and `python -m pip ...` inside `.venv` avoids Windows Application Control blocks on standalone `.exe` shims.

- **API Docs:** http://localhost:8000/docs
- **Health & Storage Status:** http://localhost:8000/health

### 2. Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000**. Three curated **`Try:`** preset cases showcase the full workflow (`Direct rule (No conflict)`, `Conflict resolved (Chronos)` from `original_corpus/`, and `Missing topic (Abstain)`).

---

## Verification & Documentation

- **Dataset & Parsing Benchmarks:** [DATASET_OVERVIEW_FOR_MENTOR.md](DATASET_OVERVIEW_FOR_MENTOR.md)
- **Test Suites & Accuracy Scorecard:** [BENCHMARKS_AND_TEST_RESULTS_FOR_MENTOR.md](BENCHMARKS_AND_TEST_RESULTS_FOR_MENTOR.md)
- **Cloud Storage & Graph Architecture:** [AWS_ARCHITECTURE_FOR_MENTOR.md](AWS_ARCHITECTURE_FOR_MENTOR.md)
