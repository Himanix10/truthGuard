"""
Unit tests for NetworkX TPCG deterministic snapshot serialization/deserialization
(`to_snapshot_dict`, `from_snapshot_dict`, `persist_snapshot`, `load_from_store`)
across LocalGraphSnapshotStore, mocked DynamoDBGraphSnapshotStore, and mocked
S3GraphSnapshotStore.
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

from app.graph.tpcg import TemporalProvenanceConflictGraph
from app.main import _sync_graph_to_storage
from app.storage.aws_adapters import DynamoDBGraphSnapshotStore, S3GraphSnapshotStore
from app.storage.factory import build_storage_bundle
from app.storage.local_adapters import LocalGraphSnapshotStore
from test_aws_adapters import FakeDynamoResource, FakeS3Client


def _build_rich_tpcg() -> TemporalProvenanceConflictGraph:
    """Create a TPCG graph containing SUPERSEDES, AMENDS, SAME_POLICY, RELATED_TO, and an isolated node."""
    graph = TemporalProvenanceConflictGraph()

    # 1. Multi-hop SUPERSEDES chain: v3 -> v2 -> v1
    graph.add_document_node(
        saved_filename="01_vpn_v1.pdf",
        original_filename="vpn_v1.pdf",
        metadata={
            "document_title": "VPN Standard v1",
            "policy_or_document_identifier": "POL-VPN-V1",
            "version_number": "1.0",
            "effective_date": "2024-01-10",
            "geographic_or_organizational_scope": "GLOBAL",
        },
        raw_text="Split tunneling permitted; 12-hour TTL.",
    )
    graph.add_document_node(
        saved_filename="02_vpn_v2.pdf",
        original_filename="vpn_v2.pdf",
        metadata={
            "document_title": "VPN Standard v2",
            "policy_or_document_identifier": "POL-VPN-V2",
            "version_number": "2.0",
            "effective_date": "2025-03-01",
            "geographic_or_organizational_scope": "GLOBAL",
            "appears_amendment_or_replacement": True,
            "referenced_parent_or_previous_policy_identifier": "POL-VPN-V1",
        },
        raw_text="Supersedes POL-VPN-V1. Full-tunnel required.",
    )
    graph.add_document_node(
        saved_filename="03_vpn_v3.pdf",
        original_filename="vpn_v3.pdf",
        metadata={
            "document_title": "ZTNA Standard v3",
            "policy_or_document_identifier": "POL-VPN-V3",
            "version_number": "3.0",
            "effective_date": "2026-02-01",
            "geographic_or_organizational_scope": "GLOBAL",
            "appears_amendment_or_replacement": True,
            "referenced_parent_or_previous_policy_identifier": "POL-VPN-V2",
        },
        raw_text="Supersedes POL-VPN-V2. ZTNA mTLS + FIDO2 mandatory.",
    )

    # 2. AMENDS addendum + RELATED_TO regional directive referencing POL-VPN-V3
    graph.add_document_node(
        saved_filename="04_vpn_addendum.pdf",
        original_filename="vpn_addendum.pdf",
        metadata={
            "document_title": "VPN Travel Kiosk Addendum",
            "policy_or_document_identifier": "ADD-VPN-2026",
            "version_number": "1.1",
            "effective_date": "2026-04-01",
            "geographic_or_organizational_scope": "GLOBAL",
            "appears_amendment_or_replacement": True,
            "referenced_parent_or_previous_policy_identifier": "POL-VPN-V3",
        },
        raw_text="Amends POL-VPN-V3 travel clause only.",
    )
    graph.add_document_node(
        saved_filename="05_eu_directive.pdf",
        original_filename="eu_directive.pdf",
        metadata={
            "document_title": "EU Data Residency Directive",
            "policy_or_document_identifier": "DIR-EU-2026",
            "version_number": "1.0",
            "effective_date": "2026-03-01",
            "geographic_or_organizational_scope": "EU",
        },
        raw_text="Applies strictly to EU workloads referencing POL-VPN-V3.",
    )

    # 3. SAME_POLICY continuity pair sharing POL-BCK-01
    graph.add_document_node(
        saved_filename="06_bck_v1.pdf",
        original_filename="bck_v1.pdf",
        metadata={
            "document_title": "Backup Standard",
            "policy_or_document_identifier": "POL-BCK-01",
            "version_number": "1.0",
            "effective_date": "2024-05-01",
            "geographic_or_organizational_scope": "GLOBAL",
        },
        raw_text="30-day snapshot retention.",
    )
    graph.add_document_node(
        saved_filename="07_bck_v2.pdf",
        original_filename="bck_v2.pdf",
        metadata={
            "document_title": "Backup Standard",
            "policy_or_document_identifier": "POL-BCK-01",
            "version_number": "2.0",
            "effective_date": "2025-07-01",
            "geographic_or_organizational_scope": "GLOBAL",
        },
        raw_text="90-day immutable WORM backup retention.",
    )

    # 4. Standalone isolated node with zero edges (unseen/live upload)
    graph.add_document_node(
        saved_filename="08_live_unlinked_memo.pdf",
        original_filename="live_unlinked_memo.pdf",
        metadata={
            "document_title": "Unseen Live Memo",
            "geographic_or_organizational_scope": "IN",
        },
        raw_text="Standalone engineering memo without cross-references.",
    )

    graph.infer_relationships()
    return graph


class TestTPCGSnapshots(unittest.TestCase):
    def test_01_node_link_round_trip_preserves_edges_attrs_and_isolated_nodes(self) -> None:
        graph = _build_rich_tpcg()
        snap = graph.to_snapshot_dict()

        self.assertTrue(snap["directed"])
        self.assertEqual(snap["node_count"], 8)
        self.assertIn("nodes", snap)
        self.assertIn("edges", snap)

        rels = {e["relationship"] for e in snap["edges"]}
        self.assertEqual(rels, {"SUPERSEDES", "AMENDS", "SAME_POLICY", "RELATED_TO"})

        restored = TemporalProvenanceConflictGraph.from_snapshot_dict(snap)
        self.assertTrue(restored.graph.is_directed())
        self.assertEqual(restored.node_count, graph.node_count)
        self.assertEqual(restored.edge_count, graph.edge_count)

        # Verify edge types and node metadata attributes preserved
        restored_rels = {e["relationship"] for e in restored.get_edges()}
        self.assertEqual(restored_rels, {"SUPERSEDES", "AMENDS", "SAME_POLICY", "RELATED_TO"})

        eu_node = restored.get_node("05_eu_directive.pdf")
        self.assertIsNotNone(eu_node)
        self.assertEqual(eu_node["scope"], "EU")
        self.assertEqual(eu_node["effective_date"], "2026-03-01")

        # Standalone node with 0 edges preserved safely
        isolated = restored.get_node("08_live_unlinked_memo.pdf")
        self.assertIsNotNone(isolated)
        self.assertEqual(isolated["scope"], "IN")
        self.assertEqual(restored.graph.degree("08_live_unlinked_memo.pdf"), 0)

        # Multi-hop lineage traversal still works identically after restore
        v1_lineage = restored.get_multihop_lineage("01_vpn_v1.pdf")
        self.assertTrue(v1_lineage["is_superseded"])
        self.assertEqual(v1_lineage["governing_document"], "03_vpn_v3.pdf")

    def test_02_empty_and_missing_snapshots(self) -> None:
        empty_graph = TemporalProvenanceConflictGraph()
        empty_snap = empty_graph.to_snapshot_dict()
        restored_empty = TemporalProvenanceConflictGraph.from_snapshot_dict(empty_snap)
        self.assertEqual(restored_empty.node_count, 0)
        self.assertEqual(restored_empty.edge_count, 0)

        self.assertEqual(TemporalProvenanceConflictGraph.from_snapshot_dict(None).node_count, 0)
        self.assertEqual(TemporalProvenanceConflictGraph.from_snapshot_dict({}).node_count, 0)

    def test_03_local_snapshot_store_latest_and_named(self) -> None:
        graph = _build_rich_tpcg()
        with tempfile.TemporaryDirectory() as tmp:
            store = LocalGraphSnapshotStore(base_dir=Path(tmp))
            # Absent snapshot returns empty graph gracefully
            self.assertEqual(TemporalProvenanceConflictGraph.load_from_store(store, "latest").node_count, 0)

            uri = graph.persist_snapshot(store, snapshot_id="snap_v1")
            self.assertTrue(Path(uri).exists())
            self.assertEqual(store.list_snapshots(), ["latest", "snap_v1"])

            loaded_latest = TemporalProvenanceConflictGraph.load_from_store(store, "latest")
            loaded_named = TemporalProvenanceConflictGraph.load_from_store(store, "snap_v1")
            self.assertEqual(loaded_latest.node_count, 8)
            self.assertEqual(loaded_named.edge_count, graph.edge_count)
            self.assertTrue(loaded_latest.get_multihop_lineage("01_vpn_v1.pdf")["is_superseded"])

    def test_04_mocked_dynamodb_and_s3_snapshot_stores(self) -> None:
        graph = _build_rich_tpcg()

        # 1. Mocked DynamoDBGraphSnapshotStore
        fake_ddb = FakeDynamoResource()
        ddb_store = DynamoDBGraphSnapshotStore(
            table_name="tg_snapshots",
            dynamodb_resource=fake_ddb,
        )
        ddb_uri = graph.persist_snapshot(ddb_store, snapshot_id="snap_ddb_01")
        self.assertEqual(ddb_uri, "dynamodb://tg_snapshots/snap_ddb_01")
        self.assertEqual(ddb_store.list_snapshots(), ["latest", "snap_ddb_01"])

        from_ddb = TemporalProvenanceConflictGraph.load_from_store(ddb_store, "latest")
        self.assertEqual(from_ddb.node_count, 8)
        self.assertEqual(from_ddb.edge_count, graph.edge_count)

        # 2. Mocked S3GraphSnapshotStore + factory selection via S3_GRAPH_SNAPSHOT_PREFIX
        fake_s3 = FakeS3Client()
        s3_store = S3GraphSnapshotStore(
            bucket_name="tg-prod-bucket",
            snapshot_prefix="snapshots/graph",
            s3_client=fake_s3,
        )
        s3_uri = graph.persist_snapshot(s3_store, snapshot_id="snap_s3_01")
        self.assertEqual(s3_uri, "s3://tg-prod-bucket/snapshots/graph/snap_s3_01.json")
        self.assertEqual(s3_store.list_snapshots(), ["latest", "snap_s3_01"])

        from_s3 = TemporalProvenanceConflictGraph.load_from_store(s3_store, "latest")
        self.assertEqual(from_s3.node_count, 8)
        self.assertEqual(from_s3.edge_count, graph.edge_count)

        # Verify factory picks S3GraphSnapshotStore when S3_GRAPH_SNAPSHOT_PREFIX is set
        with patch.dict(
            os.environ,
            {
                "STORAGE_BACKEND": "aws",
                "S3_POLICY_BUCKET": "tg-prod-bucket",
                "S3_GRAPH_SNAPSHOT_PREFIX": "snapshots/graph",
            },
            clear=False,
        ):
            with patch("boto3.client", return_value=fake_s3), patch(
                "boto3.resource", return_value=fake_ddb
            ):
                bundle = build_storage_bundle()
                self.assertIsInstance(bundle.graph_snapshots, S3GraphSnapshotStore)

    def test_05_sync_graph_to_storage_persists_versioned_and_latest_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store_dir = Path(tmp) / "store"
            upload_dir = Path(tmp) / "uploads"
            upload_dir.mkdir(parents=True, exist_ok=True)
            with patch.dict(os.environ, {"STORAGE_BACKEND": "local"}, clear=False):
                bundle = build_storage_bundle(base_dir=store_dir)

            graph = _build_rich_tpcg()
            _sync_graph_to_storage(graph, bundle, upload_dir, snapshot_id="snap_20261208T120000Z")

            snaps = bundle.graph_snapshots.list_snapshots()
            self.assertIn("latest", snaps)
            self.assertIn("snap_20261208T120000Z", snaps)

            restored = TemporalProvenanceConflictGraph.load_from_store(bundle.graph_snapshots, "latest")
            self.assertEqual(restored.node_count, 8)
            self.assertEqual(restored.edge_count, graph.edge_count)


if __name__ == "__main__":
    unittest.main(verbosity=2)
