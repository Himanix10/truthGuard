"""
Offline mocked unit tests for TruthGuard-Chronos AWS S3 and DynamoDB adapters
(`backend/app/storage/aws_adapters.py` and `factory.py`).

Uses in-memory fake S3 and DynamoDB resources plus `unittest.mock` so all
tests run offline without requiring live AWS credentials or network access.
"""

from __future__ import annotations

import io
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch
from urllib.parse import parse_qs

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.graph.tpcg import TemporalProvenanceConflictGraph
from app.storage.aws_adapters import (
    DynamoDBGraphSnapshotStore,
    DynamoDBMetadataAuditStore,
    S3DocumentStore,
    from_dynamodb_safe,
    to_dynamodb_safe,
)
from app.storage.factory import build_storage_bundle
from app.storage.interfaces import AuditRecord, StoredDocument


# ---------------------------------------------------------------------------
# Lightweight In-Memory S3 & DynamoDB Fakes
# ---------------------------------------------------------------------------


class FakeS3Client:
    """In-memory mock of boto3 S3 client supporting versioning, tags, copy, and lifecycle."""

    def __init__(self) -> None:
        self.versioning: Dict[str, Any] = {}
        self.lifecycle: Dict[str, Any] = {}
        self.objects: Dict[str, List[Dict[str, Any]]] = {}  # key -> list of version entries
        self.tags: Dict[str, List[Dict[str, str]]] = {}
        self._ver_counter = 0

    def put_bucket_versioning(self, Bucket: str, VersioningConfiguration: Dict[str, Any]) -> Dict[str, Any]:
        self.versioning[Bucket] = VersioningConfiguration
        return {}

    def put_bucket_lifecycle_configuration(
        self, Bucket: str, LifecycleConfiguration: Dict[str, Any]
    ) -> Dict[str, Any]:
        self.lifecycle[Bucket] = LifecycleConfiguration
        return {}

    def put_object(
        self,
        Bucket: str,
        Key: str,
        Body: bytes,
        Metadata: Optional[Dict[str, str]] = None,
        Tagging: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._ver_counter += 1
        version_id = f"s3v-{self._ver_counter}"
        entry = {
            "Bucket": Bucket,
            "Key": Key,
            "Body": bytes(Body),
            "Metadata": dict(Metadata or {}),
            "VersionId": version_id,
        }
        self.objects.setdefault(Key, []).append(entry)
        if Tagging:
            parsed = parse_qs(Tagging)
            self.tags[Key] = [{"Key": k, "Value": v[0]} for k, v in parsed.items()]
        return {"VersionId": version_id}

    def get_object(self, Bucket: str, Key: str, VersionId: Optional[str] = None) -> Dict[str, Any]:
        versions = self.objects.get(Key, [])
        if not versions:
            raise KeyError(f"Key not found: {Key}")
        selected = versions[-1]
        if VersionId is not None:
            matches = [v for v in versions if v["VersionId"] == VersionId]
            if not matches:
                raise KeyError(f"VersionId not found: {VersionId}")
            selected = matches[-1]
        return {
            "Body": io.BytesIO(selected["Body"]),
            "Metadata": dict(selected["Metadata"]),
            "VersionId": selected["VersionId"],
        }

    def head_object(self, Bucket: str, Key: str) -> Dict[str, Any]:
        versions = self.objects.get(Key, [])
        if not versions:
            raise KeyError(f"Key not found: {Key}")
        latest = versions[-1]
        return {
            "Metadata": dict(latest["Metadata"]),
            "VersionId": latest["VersionId"],
        }

    def copy_object(
        self,
        Bucket: str,
        Key: str,
        CopySource: Dict[str, str],
        Metadata: Optional[Dict[str, str]] = None,
        MetadataDirective: str = "COPY",
    ) -> Dict[str, Any]:
        src_key = CopySource["Key"]
        src = self.objects[src_key][-1]
        new_meta = dict(Metadata) if MetadataDirective == "REPLACE" and Metadata is not None else dict(src["Metadata"])
        return self.put_object(Bucket=Bucket, Key=Key, Body=src["Body"], Metadata=new_meta)

    def put_object_tagging(self, Bucket: str, Key: str, Tagging: Dict[str, Any]) -> Dict[str, Any]:
        self.tags[Key] = list(Tagging.get("TagSet", []))
        return {}

    def get_object_tagging(self, Bucket: str, Key: str) -> Dict[str, Any]:
        return {"TagSet": list(self.tags.get(Key, []))}

    def list_objects_v2(
        self, Bucket: str, Prefix: str = "", ContinuationToken: Optional[str] = None
    ) -> Dict[str, Any]:
        contents = [
            {"Key": k}
            for k in sorted(self.objects.keys())
            if k.startswith(Prefix)
        ]
        return {"Contents": contents, "IsTruncated": False}


class FakeDynamoTable:
    """In-memory mock of a boto3 DynamoDB Table resource."""

    def __init__(self, name: str, key_name: str, supports_gsi: bool = True) -> None:
        self.name = name
        self.key_name = key_name
        self.supports_gsi = supports_gsi
        self.items: Dict[str, Dict[str, Any]] = {}

    def put_item(self, Item: Dict[str, Any]) -> Dict[str, Any]:
        pk = str(Item[self.key_name])
        self.items[pk] = dict(Item)
        return {}

    def get_item(self, Key: Dict[str, Any]) -> Dict[str, Any]:
        pk = str(Key[self.key_name])
        if pk in self.items:
            return {"Item": dict(self.items[pk])}
        return {}

    def scan(self, **kwargs: Any) -> Dict[str, Any]:
        return {"Items": [dict(v) for v in self.items.values()]}

    def query(self, **kwargs: Any) -> Dict[str, Any]:
        if not self.supports_gsi:
            raise RuntimeError("GSI not provisioned")
        # Support verdict-created_at-index filtering in tests
        cond = kwargs.get("KeyConditionExpression")
        verdict_val = None
        if cond is not None and hasattr(cond, "_values"):
            verdict_val = cond._values[1]
        matched = [
            dict(v)
            for v in self.items.values()
            if verdict_val is None or v.get("verdict") == verdict_val
        ]
        matched.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
        limit = kwargs.get("Limit")
        if limit is not None:
            matched = matched[: int(limit)]
        return {"Items": matched}


class FakeDynamoResource:
    """In-memory mock of boto3.resource('dynamodb')."""

    def __init__(self, supports_gsi: bool = True) -> None:
        self.created_tables: List[Dict[str, Any]] = []
        self.supports_gsi = supports_gsi
        self.tables: Dict[str, FakeDynamoTable] = {}

    def create_table(self, **kwargs: Any) -> FakeDynamoTable:
        name = kwargs["TableName"]
        if name in self.tables:
            exc = type("ResourceInUseException", (Exception,), {})
            raise exc(f"Table {name} already exists")
        self.created_tables.append(kwargs)
        key_name = kwargs["KeySchema"][0]["AttributeName"]
        tbl = FakeDynamoTable(name=name, key_name=key_name, supports_gsi=self.supports_gsi)
        self.tables[name] = tbl
        return tbl

    def Table(self, name: str) -> FakeDynamoTable:
        if name not in self.tables:
            key_name = (
                "snapshot_id"
                if "snapshot" in name
                else ("audit_id" if "audit" in name else "doc_id")
            )
            self.tables[name] = FakeDynamoTable(
                name=name, key_name=key_name, supports_gsi=self.supports_gsi
            )
        return self.tables[name]


# ---------------------------------------------------------------------------
# Test Cases
# ---------------------------------------------------------------------------


class TestAWSAdapters(unittest.TestCase):
    def test_01_factory_switches_between_local_and_aws(self) -> None:
        fake_s3 = FakeS3Client()
        fake_ddb = FakeDynamoResource()

        def fake_boto3_client(service: str, **kwargs: Any) -> Any:
            self.assertEqual(service, "s3")
            return fake_s3

        def fake_boto3_resource(service: str, **kwargs: Any) -> Any:
            self.assertEqual(service, "dynamodb")
            return fake_ddb

        with patch.dict(
            os.environ,
            {
                "STORAGE_BACKEND": "aws",
                "S3_POLICY_BUCKET": "truthguard-test-bucket",
                "AWS_REGION": "us-east-1",
            },
            clear=False,
        ):
            with patch("boto3.client", side_effect=fake_boto3_client), patch(
                "boto3.resource", side_effect=fake_boto3_resource
            ):
                bundle = build_storage_bundle()
                self.assertEqual(bundle.backend_name, "aws")
                self.assertIsInstance(bundle.documents, S3DocumentStore)
                self.assertIsInstance(bundle.graph_snapshots, DynamoDBGraphSnapshotStore)
                self.assertIsInstance(bundle.metadata_audit, DynamoDBMetadataAuditStore)

        # Missing bucket fails loudly in aws mode
        with patch.dict(
            os.environ,
            {"STORAGE_BACKEND": "aws", "S3_POLICY_BUCKET": "", "AWS_S3_BUCKET": ""},
            clear=False,
        ):
            with self.assertRaises(ValueError):
                build_storage_bundle()

    def test_02_s3_versioning_lifecycle_and_retrieval(self) -> None:
        fake_s3 = FakeS3Client()
        store = S3DocumentStore(
            bucket_name="tg-policies-prod",
            region="ap-south-1",
            auto_configure_bucket=True,
            archive_storage_class="GLACIER",
            archive_transition_days=30,
            s3_client=fake_s3,
        )

        # Verify bucket versioning & lifecycle configuration were applied
        self.assertEqual(fake_s3.versioning["tg-policies-prod"]["Status"], "Enabled")
        rules = fake_s3.lifecycle["tg-policies-prod"]["Rules"]
        self.assertEqual(rules[0]["Transitions"][0]["StorageClass"], "GLACIER")
        self.assertEqual(rules[0]["NoncurrentVersionTransitions"][0]["StorageClass"], "GLACIER")

        # Save v1 and v2 of same doc_id
        doc_v1 = store.save_document(
            doc_id="POL-IAM-01",
            filename="iam.pdf",
            content=b"%PDF-v1-content",
            version="1.0",
            effective_date="2024-01-01",
            scope="GLOBAL",
            lifecycle_state="ACTIVE",
        )
        doc_v2 = store.save_document(
            doc_id="POL-IAM-01",
            filename="iam.pdf",
            content=b"%PDF-v2-content",
            version="2.0",
            effective_date="2026-01-01",
            scope="GLOBAL",
            lifecycle_state="ACTIVE",
        )

        self.assertTrue(doc_v1.uri.startswith("s3://tg-policies-prod/"))
        self.assertIn("s3_version_id", doc_v1.extra_metadata)
        self.assertNotEqual(
            doc_v1.extra_metadata["s3_version_id"],
            doc_v2.extra_metadata["s3_version_id"],
        )

        # Retrieve bytes by policy version and by explicit S3 VersionId
        self.assertEqual(store.get_document_bytes("POL-IAM-01", version="1.0"), b"%PDF-v1-content")
        self.assertEqual(
            store.get_document_bytes(
                "POL-IAM-01",
                version="2.0",
                version_id=doc_v2.extra_metadata["s3_version_id"],
            ),
            b"%PDF-v2-content",
        )

        # Transition v1: ACTIVE -> SUPERSEDED -> ARCHIVED without deleting original bytes
        sup_v1 = store.set_lifecycle_state("POL-IAM-01", "SUPERSEDED", version="1.0")
        self.assertIsNotNone(sup_v1)
        self.assertEqual(sup_v1.lifecycle_state, "SUPERSEDED")
        self.assertIn("archive_uri", sup_v1.extra_metadata)
        self.assertEqual(store.get_document_bytes("POL-IAM-01", version="1.0"), b"%PDF-v1-content")

        arch_v1 = store.set_lifecycle_state("POL-IAM-01", "ARCHIVED", version="1.0")
        self.assertIsNotNone(arch_v1)
        self.assertEqual(arch_v1.lifecycle_state, "ARCHIVED")

        all_docs = store.list_documents(include_archived=True)
        non_archived = store.list_documents(include_archived=False)
        self.assertEqual(len(all_docs), 2)
        self.assertEqual(len(non_archived), 1)
        self.assertEqual(non_archived[0].version, "2.0")

    def test_03_dynamodb_decimal_conversion_and_snapshot_round_trip(self) -> None:
        sample = {"score": 0.962, "count": 42, "nested": [{"ratio": 1.5, "ok": True}]}
        ddb_safe = to_dynamodb_safe(sample)
        self.assertIsInstance(ddb_safe["score"], Decimal)
        self.assertIsInstance(ddb_safe["nested"][0]["ratio"], Decimal)
        restored_nums = from_dynamodb_safe(ddb_safe)
        self.assertEqual(restored_nums, sample)
        self.assertIsInstance(restored_nums["count"], int)
        self.assertIsInstance(restored_nums["score"], float)

        fake_ddb = FakeDynamoResource()
        snap_store = DynamoDBGraphSnapshotStore(
            table_name="tg_snapshots",
            auto_create_table=True,
            dynamodb_resource=fake_ddb,
        )
        # Re-calling ensure_table handles ResourceInUseException gracefully
        snap_store.ensure_table()

        graph = TemporalProvenanceConflictGraph()
        graph.add_document_node(
            saved_filename="doc_a.txt",
            original_filename="doc_a.txt",
            metadata={"document_title": "Base Policy", "policy_or_document_identifier": "POL-A", "version_number": "1.0"},
            raw_text="Base policy rule.",
        )
        graph.add_document_node(
            saved_filename="doc_b.txt",
            original_filename="doc_b.txt",
            metadata={
                "document_title": "New Policy",
                "policy_or_document_identifier": "POL-B",
                "version_number": "2.0",
                "referenced_parent_or_previous_policy_identifier": "POL-A",
                "appears_amendment_or_replacement": True,
            },
            raw_text="Supersedes POL-A in full.",
        )
        graph.infer_relationships()

        uri = snap_store.save_snapshot(graph.to_snapshot(), snapshot_id="snap_2026_12")
        self.assertEqual(uri, "dynamodb://tg_snapshots/snap_2026_12")
        self.assertEqual(snap_store.list_snapshots(), ["latest", "snap_2026_12"])

        latest_snap = snap_store.load_snapshot("latest")
        named_snap = snap_store.load_snapshot("snap_2026_12")
        self.assertIsNotNone(latest_snap)
        self.assertIsNotNone(named_snap)

        restored_graph = TemporalProvenanceConflictGraph()
        restored_graph.load_snapshot(latest_snap)
        self.assertEqual(restored_graph.node_count, 2)
        self.assertEqual(restored_graph.edge_count, 1)
        self.assertEqual(restored_graph.get_edges()[0]["relationship"], "SUPERSEDES")

    def test_04_dynamodb_metadata_upsert_and_audit_filtering(self) -> None:
        # Test both GSI query path and fallback scan path
        for supports_gsi in (True, False):
            fake_ddb = FakeDynamoResource(supports_gsi=supports_gsi)
            audit_store = DynamoDBMetadataAuditStore(
                metadata_table_name="tg_meta",
                audit_table_name="tg_audit",
                auto_create_tables=True,
                dynamodb_resource=fake_ddb,
            )
            audit_store.ensure_tables()

            stored = StoredDocument(
                doc_id="POL-SEC-99",
                filename="sec99.pdf",
                uri="s3://tg-policies-prod/policies/docs/POL-SEC-99/v1.0_sec99.pdf",
                version="1.0",
                effective_date="2026-01-15",
                scope="GLOBAL",
                lifecycle_state="ACTIVE",
                sha256="abc123",
                extra_metadata={"confidence": 0.99, "pages": 8},
            )
            audit_store.upsert_policy_metadata(stored)
            fetched = audit_store.get_policy_metadata("POL-SEC-99")
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched["lifecycle_state"], "ACTIVE")
            self.assertEqual(fetched["extra_metadata"]["pages"], 8)
            self.assertAlmostEqual(fetched["extra_metadata"]["confidence"], 0.99)

            # Append INGESTION + RESOLVED / CONFLICT / ABSTAIN records
            audit_store.append_audit_record(
                AuditRecord(
                    audit_id="",
                    event_type="INGESTION",
                    verdict=None,
                    doc_ids=["POL-SEC-99"],
                    payload={"size_bytes": 1024},
                )
            )
            for idx, (v, q) in enumerate([
                ("RESOLVED", "What is the FIDO2 requirement?"),
                ("CONFLICT", "Purge telemetry in 90 days or keep 7 years?"),
                ("ABSTAIN", "What orbital satellite encryption key applies?"),
            ]):
                audit_store.append_audit_record(
                    AuditRecord(
                        audit_id=f"aud-{idx}",
                        event_type="QUERY_VERDICT",
                        verdict=v,
                        doc_ids=["POL-SEC-99"],
                        query_text=q,
                        payload={"confidence": 0.95},
                        created_at=f"2026-12-08T10:0{idx}:00+00:00",
                    )
                )

            self.assertEqual(len(audit_store.list_audit_records(limit=10)), 4)
            self.assertEqual(len(audit_store.list_audit_records(limit=2)), 2)
            self.assertEqual(len(audit_store.list_audit_records(verdict="RESOLVED")), 1)
            self.assertEqual(len(audit_store.list_audit_records(verdict="CONFLICT")), 1)
            self.assertEqual(len(audit_store.list_audit_records(verdict="ABSTAIN")), 1)
            self.assertEqual(
                audit_store.list_audit_records(verdict="CONFLICT")[0].query_text,
                "Purge telemetry in 90 days or keep 7 years?",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
