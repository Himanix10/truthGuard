"""
Unit tests for TruthGuard-Chronos modular storage layer (`backend/app/storage/`),
TPCG snapshot persistence, and ArbitrationAgent audit logging.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.agents.retriever_chrono_annotator as rca
from app.agents.arbitration_agent import ArbitrationAgent
from app.graph.tpcg import TemporalProvenanceConflictGraph
from app.ingestion.metadata_extractor import extract_document_metadata
from app.main import _resolve_storage_fields, _sync_graph_to_storage
from app.storage import (
    AuditRecord,
    DocumentStore,
    GraphSnapshotStore,
    MetadataAuditStore,
    StoredDocument,
    build_storage_bundle,
)


class TestStorageAdapters(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.store_dir = Path(self.tmp_dir.name) / "local_store"
        self.upload_dir = Path(self.tmp_dir.name) / "uploads"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        with patch.dict(os.environ, {"STORAGE_BACKEND": "local"}, clear=False):
            self.bundle = build_storage_bundle(base_dir=self.store_dir)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_factory_defaults_and_interfaces(self) -> None:
        self.assertEqual(self.bundle.backend_name, "local")
        self.assertIsInstance(self.bundle.documents, DocumentStore)
        self.assertIsInstance(self.bundle.graph_snapshots, GraphSnapshotStore)
        self.assertIsInstance(self.bundle.metadata_audit, MetadataAuditStore)

        with patch.dict(os.environ, {"STORAGE_BACKEND": "unsupported_cloud"}):
            with self.assertRaises(ValueError):
                build_storage_bundle(base_dir=self.store_dir)

    def test_02_document_versioning_and_lifecycle_transitions(self) -> None:
        v1_bytes = b"Policy ID: POL-SEC-01\nVersion: 1.0\nLegacy VPN 12h timeout."
        v2_bytes = b"Policy ID: POL-SEC-01\nVersion: 2.0\nZTNA 4h timeout."

        doc_v1 = self.bundle.documents.save_document(
            doc_id="POL-SEC-01",
            filename="vpn_policy.txt",
            content=v1_bytes,
            version="1.0",
            effective_date="2024-01-15",
            scope="GLOBAL",
            lifecycle_state="ACTIVE",
        )
        doc_v2 = self.bundle.documents.save_document(
            doc_id="POL-SEC-01",
            filename="vpn_policy.txt",
            content=v2_bytes,
            version="2.0",
            effective_date="2026-01-15",
            scope="GLOBAL",
            lifecycle_state="ACTIVE",
        )

        # Both versioned files exist on disk under <doc_id>/v<version>_<filename>
        self.assertTrue(Path(doc_v1.uri).exists())
        self.assertTrue(Path(doc_v2.uri).exists())
        self.assertIn("v1.0_vpn_policy.txt", doc_v1.uri)
        self.assertIn("v2.0_vpn_policy.txt", doc_v2.uri)

        # Mark v1 as SUPERSEDED without deleting its bytes
        updated_v1 = self.bundle.documents.set_lifecycle_state(
            doc_id="POL-SEC-01",
            lifecycle_state="SUPERSEDED",
            version="1.0",
        )
        self.assertIsNotNone(updated_v1)
        self.assertEqual(updated_v1.lifecycle_state, "SUPERSEDED")
        self.assertEqual(self.bundle.documents.get_document_bytes("POL-SEC-01", version="1.0"), v1_bytes)
        self.assertEqual(self.bundle.documents.get_document_bytes("POL-SEC-01", version="2.0"), v2_bytes)

        # Archive v1 and test include_archived filtering
        self.bundle.documents.set_lifecycle_state("POL-SEC-01", "ARCHIVED", version="1.0")
        all_docs = self.bundle.documents.list_documents(include_archived=True)
        active_only = self.bundle.documents.list_documents(include_archived=False)
        self.assertEqual(len(all_docs), 2)
        self.assertEqual(len(active_only), 1)
        self.assertEqual(active_only[0].version, "2.0")

    def test_03_tpcg_snapshot_round_trip_and_supersession_sync(self) -> None:
        v1_text = (
            "Document Title: Remote Access Policy v1\n"
            "Policy ID: POL-RA-V1\n"
            "Version: 1.0\n"
            "Effective Date: 2024-02-01\n"
            "Scope: GLOBAL\n\n"
            "Split tunneling is permitted for remote workers."
        )
        v2_text = (
            "Document Title: Remote Access Policy v2\n"
            "Policy ID: POL-RA-V2\n"
            "Version: 2.0\n"
            "Effective Date: 2026-02-01\n"
            "Scope: GLOBAL\n"
            "Supersedes: POL-RA-V1\n\n"
            "Split tunneling is prohibited; ZTNA mTLS is mandatory."
        )
        p1 = self.upload_dir / "11111111_ra_v1.txt"
        p2 = self.upload_dir / "22222222_ra_v2.txt"
        p1.write_text(v1_text, encoding="utf-8")
        p2.write_text(v2_text, encoding="utf-8")

        graph = TemporalProvenanceConflictGraph()
        graph.build_from_directory(self.upload_dir)
        _sync_graph_to_storage(graph, self.bundle, self.upload_dir)

        # Verify POL-RA-V1 was marked SUPERSEDED non-destructively and POL-RA-V2 is ACTIVE
        meta_v1 = self.bundle.metadata_audit.get_policy_metadata("POL-RA-V1")
        meta_v2 = self.bundle.metadata_audit.get_policy_metadata("POL-RA-V2")
        self.assertIsNotNone(meta_v1)
        self.assertIsNotNone(meta_v2)
        self.assertEqual(meta_v1["lifecycle_state"], "SUPERSEDED")
        self.assertEqual(meta_v2["lifecycle_state"], "ACTIVE")

        # Verify snapshot round-trip into a fresh TPCG instance
        loaded_snap = self.bundle.graph_snapshots.load_snapshot("latest")
        self.assertIsNotNone(loaded_snap)
        restored = TemporalProvenanceConflictGraph()
        restored.load_snapshot(loaded_snap)
        self.assertEqual(restored.node_count, 2)
        self.assertEqual(restored.edge_count, 1)
        self.assertEqual(restored.get_edges()[0]["relationship"], "SUPERSEDES")
        self.assertIn("latest", self.bundle.graph_snapshots.list_snapshots())

    def test_04_sqlite_audit_log_filtering_and_arbitration_logging(self) -> None:
        # Direct audit filtering across RESOLVED / CONFLICT / ABSTAIN
        for verdict, query in [
            ("RESOLVED", "What is the current MFA standard?"),
            ("CONFLICT", "Purge logs in 90 days or keep for 7 years?"),
            ("ABSTAIN", "What orbital satellite encryption key length is required?"),
        ]:
            self.bundle.metadata_audit.append_audit_record(
                AuditRecord(
                    audit_id="",
                    event_type="QUERY_VERDICT",
                    verdict=verdict,
                    doc_ids=["POL-TEST-1"],
                    query_text=query,
                    payload={"source": "unit_test"},
                )
            )

        self.assertEqual(len(self.bundle.metadata_audit.list_audit_records(limit=10)), 3)
        self.assertEqual(len(self.bundle.metadata_audit.list_audit_records(verdict="RESOLVED")), 1)
        self.assertEqual(len(self.bundle.metadata_audit.list_audit_records(verdict="CONFLICT")), 1)
        self.assertEqual(len(self.bundle.metadata_audit.list_audit_records(verdict="ABSTAIN")), 1)

        # End-to-end ArbitrationAgent audit trail emission (offline lexical mode)
        doc_path = self.upload_dir / "33333333_mfa_policy.txt"
        doc_path.write_text(
            "Document Title: MFA Policy\nPolicy ID: POL-MFA-1\nVersion: 1.0\n"
            "Effective Date: 2026-01-01\nScope: GLOBAL\n\n"
            "All employees must use FIDO2 hardware security keys for corporate SSO.",
            encoding="utf-8",
        )
        graph = TemporalProvenanceConflictGraph()
        graph.build_from_directory(self.upload_dir)

        prev_flag = rca._EMBEDDING_MODEL_LOAD_FAILED
        rca._EMBEDDING_MODEL_LOAD_FAILED = True
        try:
            agent = ArbitrationAgent(
                tpcg=graph,
                upload_dir=self.upload_dir,
                metadata_audit=self.bundle.metadata_audit,
            )
            res = agent.run("What quantum satellite orbital telemetry rule applies?", top_k=3)
            self.assertEqual(res["outcome"], "ABSTAIN")
        finally:
            rca._EMBEDDING_MODEL_LOAD_FAILED = prev_flag

        abstain_logs = self.bundle.metadata_audit.list_audit_records(verdict="ABSTAIN")
        self.assertEqual(len(abstain_logs), 2)
        self.assertIn("quantum satellite", abstain_logs[0].query_text.lower())

    def test_05_graceful_fallback_for_missing_optional_metadata(self) -> None:
        noisy_text = "Internal SecOps Notes\n\nJust some informal operational reminders without headers."
        meta = extract_document_metadata(noisy_text, fallback_filename="unseen_memo.txt")
        fields = _resolve_storage_fields("abcd1234_unseen_memo.txt", "unseen_memo.txt", meta)
        self.assertEqual(fields["doc_id"], "unseen_memo")
        self.assertEqual(fields["version"], "1.0")
        self.assertEqual(fields["scope"], "GLOBAL")
        self.assertEqual(fields["effective_date"], "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
