"""
End-to-End Evaluation & Latency Profiler against `backend/data/ground_truth.jsonl`
and the 60-PDF compliance corpus (`backend/data/synthetic_corpus/`).

Measures:
  1. Ingestion & TPCG build timing (PDF parsing, metadata extraction, graph inference).
  2. Per-category and per-verdict precision on SUPERSEDES chains, partial AMENDS,
     SAME_POLICY continuity, regional scope overrides, unresolved CONFLICT, and
     Hard Abstention (ABSTAIN).
  3. Retrieval & per-stage latency bottlenecks (min / avg / p95 / max ms).

Usage:
    python data_gen/eval_ground_truth.py
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.agents.retriever_chrono_annotator as rca
from app.agents.arbitration_agent import ArbitrationAgent
from app.graph.tpcg import TemporalProvenanceConflictGraph, get_original_filename
from app.ingestion.metadata_extractor import extract_document_metadata
from app.ingestion.pdf_extractor import extract_pdf_text
from app.storage.local_adapters import SQLiteMetadataAuditStore


CORPUS_DIR = BACKEND_DIR / "data" / "synthetic_corpus"
MANIFEST_PATH = BACKEND_DIR / "data" / "ground_truth.jsonl"
REPORT_PATH = BACKEND_DIR / "data" / "ground_truth_eval_results.json"


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def main() -> None:
    # Avoid 39s HuggingFace retry backoff in offline benchmark runs if model isn't cached
    rca._EMBEDDING_MODEL_LOAD_FAILED = True

    pdfs = sorted(CORPUS_DIR.glob("*.pdf"))
    print(f"Evaluating {MANIFEST_PATH.name} against {len(pdfs)} PDFs in {CORPUS_DIR}...")

    # ------------------------------------------------------------------
    # 1. Profile PDF Parsing, Metadata Extraction & TPCG Build by Tier
    # ------------------------------------------------------------------
    parse_times_ms: Dict[str, float] = {}
    meta_times_ms: Dict[str, float] = {}
    tpcg = TemporalProvenanceConflictGraph()

    t_ingest_start = time.perf_counter()
    for pdf_path in pdfs:
        t0 = time.perf_counter()
        raw_text = extract_pdf_text(pdf_path)
        parse_times_ms[pdf_path.name] = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        orig_name = get_original_filename(pdf_path.name)
        meta = extract_document_metadata(raw_text, orig_name)
        meta_times_ms[pdf_path.name] = (time.perf_counter() - t1) * 1000.0

        tpcg.add_document_node(
            saved_filename=pdf_path.name,
            original_filename=orig_name,
            metadata=meta,
            raw_text=raw_text,
        )

    t_infer_start = time.perf_counter()
    tpcg.infer_relationships()
    infer_ms = (time.perf_counter() - t_infer_start) * 1000.0
    total_ingest_ms = (time.perf_counter() - t_ingest_start) * 1000.0

    # Index node IDs / policy IDs for fast edge & citation matching
    node_id_by_policy: Dict[str, List[str]] = defaultdict(list)
    for nid in tpcg.graph.nodes:
        nd = tpcg.get_node(nid) or {}
        pid = (nd.get("document_identifier") or "").strip().upper()
        if pid:
            node_id_by_policy[pid].append(nid)
        node_id_by_policy[nid.upper()].append(nid)

    # ------------------------------------------------------------------
    # 2. Evaluate All Ground-Truth Cases
    # ------------------------------------------------------------------
    cases = [
        json.loads(line)
        for line in MANIFEST_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    agent = ArbitrationAgent(tpcg=tpcg, upload_dir=CORPUS_DIR)
    retriever = agent.retriever

    results: List[Dict[str, Any]] = []
    retrieval_latencies_ms: List[float] = []
    e2e_latencies_ms: List[float] = []
    cat_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    verdict_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})

    edge_hits = 0
    edge_total = 0
    stale_leaks = 0
    active_recall_hits = 0
    active_recall_total = 0

    for case in cases:
        cid = case["case_id"]
        cat = case["category"]
        query = case["query"]
        expected = case["expected_verdict"]

        # Measure retrieval step separately
        tr0 = time.perf_counter()
        ret_res = retriever.run(question=query, top_k=5)
        ret_ms = (time.perf_counter() - tr0) * 1000.0
        retrieval_latencies_ms.append(ret_ms)

        # Measure full 4-stage arbitration pipeline
        ta0 = time.perf_counter()
        arb_res = agent.run(question=query, top_k=5)
        arb_ms = (time.perf_counter() - ta0) * 1000.0
        e2e_latencies_ms.append(arb_ms)

        actual = arb_res.get("outcome", "ABSTAIN")
        passed = actual == expected

        cat_stats[cat]["total"] += 1
        verdict_stats[expected]["total"] += 1
        if passed:
            cat_stats[cat]["passed"] += 1
            verdict_stats[expected]["passed"] += 1

        # Check expected TPCG edges
        for exp_edge in case.get("expected_edges", []):
            edge_total += 1
            src_keys = node_id_by_policy.get(exp_edge["source"].upper(), [])
            tgt_keys = node_id_by_policy.get(exp_edge["target"].upper(), [])
            found_edge = any(
                tpcg.graph.has_edge(s, t)
                and (tpcg.graph.get_edge_data(s, t) or {}).get("relationship") == exp_edge["relationship"]
                for s in src_keys
                for t in tgt_keys
            )
            if found_edge:
                edge_hits += 1

        # Check cited / retrieved active docs vs forbidden stale docs
        cited_blobs = " ".join(
            [
                str(c.get("filename", "")) + " " + str(c.get("document_identifier", ""))
                for c in arb_res.get("citations", [])
            ]
            + [arb_res.get("final_answer", "")]
        ).upper()
        retrieved_blobs = " ".join(
            str(p.get("original_filename", "")) + " " + str((p.get("metadata") or {}).get("document_identifier", ""))
            for p in ret_res.get("retrieved_passages", [])
        ).upper()

        if case.get("expected_active_docs"):
            active_recall_total += 1
            if any(doc.upper() in retrieved_blobs for doc in case["expected_active_docs"]):
                active_recall_hits += 1

        for stale_doc in case.get("forbidden_stale_docs", []):
            if stale_doc.upper() in cited_blobs and actual == "RESOLVED":
                stale_leaks += 1

        results.append({
            "case_id": cid,
            "category": cat,
            "expected": expected,
            "actual": actual,
            "passed": passed,
            "retrieval_ms": round(ret_ms, 2),
            "e2e_ms": round(arb_ms, 2),
            "resolution_basis": arb_res.get("resolution_basis", ""),
        })

    total_passed = sum(1 for r in results if r["passed"])
    summary = {
        "corpus_files": len(pdfs),
        "tpcg_nodes": tpcg.node_count,
        "tpcg_edges": tpcg.edge_count,
        "ingestion_timings_ms": {
            "total_pdf_parse_ms": round(sum(parse_times_ms.values()), 2),
            "total_metadata_ms": round(sum(meta_times_ms.values()), 2),
            "tpcg_infer_relationships_ms": round(infer_ms, 2),
            "total_ingest_build_ms": round(total_ingest_ms, 2),
            "slowest_5_pdfs_parse_ms": sorted(
                ((name, round(ms, 2)) for name, ms in parse_times_ms.items()),
                key=lambda x: x[1],
                reverse=True,
            )[:5],
        },
        "query_latency_ms": {
            "retrieval_avg_ms": round(sum(retrieval_latencies_ms) / len(retrieval_latencies_ms), 2),
            "retrieval_p95_ms": round(_percentile(retrieval_latencies_ms, 95), 2),
            "retrieval_max_ms": round(max(retrieval_latencies_ms), 2),
            "e2e_avg_ms": round(sum(e2e_latencies_ms) / len(e2e_latencies_ms), 2),
            "e2e_p95_ms": round(_percentile(e2e_latencies_ms, 95), 2),
            "e2e_max_ms": round(max(e2e_latencies_ms), 2),
        },
        "accuracy": {
            "overall_passed": total_passed,
            "overall_total": len(cases),
            "overall_pct": round(100.0 * total_passed / len(cases), 1),
            "by_verdict": dict(verdict_stats),
            "by_category": dict(cat_stats),
            "tpcg_expected_edge_recall": f"{edge_hits}/{edge_total}",
            "active_doc_retrieval_recall": f"{active_recall_hits}/{active_recall_total}",
            "stale_doc_citations_in_resolved": stale_leaks,
        },
        "failed_cases": [r for r in results if not r["passed"]],
    }

    REPORT_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== 60-PDF Ground-Truth Evaluation Summary ===")
    print(f"Overall Verdict Accuracy : {total_passed}/{len(cases)} ({summary['accuracy']['overall_pct']}%)")
    print(f"Expected TPCG Edges      : {edge_hits}/{edge_total}")
    print(f"Active Doc Recall@5      : {active_recall_hits}/{active_recall_total}")
    print(f"Stale Citations Leaked   : {stale_leaks}")
    print("By Verdict:")
    for v, st in verdict_stats.items():
        print(f"  {v:10s}: {st['passed']}/{st['total']}")
    print("By Category:")
    for c, st in cat_stats.items():
        print(f"  {c:32s}: {st['passed']}/{st['total']}")
    print("\n=== Ingestion & Query Latency Profile ===")
    print(f"PDF Parse (60 docs)      : {summary['ingestion_timings_ms']['total_pdf_parse_ms']} ms")
    print(f"Metadata Extract         : {summary['ingestion_timings_ms']['total_metadata_ms']} ms")
    print(f"TPCG Infer Relationships : {summary['ingestion_timings_ms']['tpcg_infer_relationships_ms']} ms")
    print(f"Total Build              : {summary['ingestion_timings_ms']['total_ingest_build_ms']} ms")
    print(f"Retrieval Avg / P95 / Max: {summary['query_latency_ms']['retrieval_avg_ms']} / {summary['query_latency_ms']['retrieval_p95_ms']} / {summary['query_latency_ms']['retrieval_max_ms']} ms")
    print(f"E2E Pipeline Avg/P95/Max : {summary['query_latency_ms']['e2e_avg_ms']} / {summary['query_latency_ms']['e2e_p95_ms']} / {summary['query_latency_ms']['e2e_max_ms']} ms")
    print("Slowest 5 PDFs to parse  :", summary["ingestion_timings_ms"]["slowest_5_pdfs_parse_ms"])
    if summary["failed_cases"]:
        print("\nFailed Cases:")
        for fc in summary["failed_cases"]:
            print(f"  {fc['case_id']} ({fc['category']}): expected={fc['expected']}, actual={fc['actual']} | {fc['resolution_basis'][:100]}")


if __name__ == "__main__":
    main()
