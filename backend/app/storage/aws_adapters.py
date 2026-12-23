"""AWS S3 and Amazon DynamoDB cloud storage adapters for TruthGuard-Chronos."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from app.storage.interfaces import (
    VALID_EVENT_TYPES,
    VALID_LIFECYCLE_STATES,
    VALID_VERDICTS,
    AuditRecord,
    DocumentStore,
    GraphSnapshotStore,
    MetadataAuditStore,
    StoredDocument,
)

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_segment(value: str, fallback: str = "unknown") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._\-]", "_", (value or "").strip())
    return cleaned or fallback


def _norm_version(version: Optional[str]) -> str:
    clean = (version or "1.0").strip().lstrip("vV")
    return clean or "1.0"


def _ascii_meta_val(value: Any, max_len: int = 1024) -> str:
    """Sanitize metadata values for S3 HTTP header compatibility (US-ASCII)."""
    text = str(value if value is not None else "")
    return text.encode("ascii", errors="replace").decode("ascii")[:max_len]


def _get_aws_region(region: Optional[str] = None) -> str:
    return (
        region
        or os.environ.get("AWS_REGION")
        or os.environ.get("AWS_DEFAULT_REGION")
        or "us-east-1"
    ).strip()


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def to_dynamodb_safe(obj: Any) -> Any:
    """Recursively convert Python floats into Decimal for DynamoDB serialization."""
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, int):
        return obj
    if isinstance(obj, dict):
        return {str(k): to_dynamodb_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_dynamodb_safe(item) for item in obj]
    if isinstance(obj, set):
        return {to_dynamodb_safe(item) for item in obj}
    return obj


def from_dynamodb_safe(obj: Any) -> Any:
    """Recursively convert DynamoDB Decimal values back into int or float."""
    if isinstance(obj, Decimal):
        if obj == obj.to_integral_value():
            return int(obj)
        return float(obj)
    if isinstance(obj, dict):
        return {k: from_dynamodb_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [from_dynamodb_safe(item) for item in obj]
    if isinstance(obj, set):
        return {from_dynamodb_safe(item) for item in obj}
    return obj


def _import_boto3():
    try:
        import boto3
        from botocore.exceptions import ClientError

        return boto3, ClientError
    except ImportError as exc:
        raise ImportError(
            "boto3 is required for STORAGE_BACKEND=aws. Install it via `pip install boto3`."
        ) from exc


# ---------------------------------------------------------------------------
# S3 Document Store
# ---------------------------------------------------------------------------


class S3DocumentStore(DocumentStore):
    """Amazon S3 implementation of DocumentStore with Object Versioning & Lifecycle archival."""

    def __init__(
        self,
        bucket_name: Optional[str] = None,
        region: Optional[str] = None,
        key_prefix: Optional[str] = None,
        auto_configure_bucket: Optional[bool] = None,
        archive_storage_class: Optional[str] = None,
        archive_transition_days: Optional[int] = None,
        s3_client: Any = None,
    ):
        resolved_bucket = (
            bucket_name
            or os.environ.get("S3_POLICY_BUCKET")
            or os.environ.get("AWS_S3_BUCKET")
            or ""
        ).strip()
        if not resolved_bucket:
            raise ValueError(
                "S3_POLICY_BUCKET environment variable (or bucket_name) is required when STORAGE_BACKEND=aws."
            )

        self.bucket_name = resolved_bucket
        self.region = _get_aws_region(region)
        self.key_prefix = (
            key_prefix or os.environ.get("S3_KEY_PREFIX") or "policies"
        ).strip("/")
        self.archive_storage_class = (
            archive_storage_class
            or os.environ.get("S3_ARCHIVE_STORAGE_CLASS")
            or "GLACIER"
        ).strip().upper()
        self.archive_transition_days = int(
            archive_transition_days
            if archive_transition_days is not None
            else (os.environ.get("S3_ARCHIVE_TRANSITION_DAYS") or 30)
        )

        if s3_client is not None:
            self.s3 = s3_client
            self._client_error_cls = Exception
        else:
            boto3, client_error_cls = _import_boto3()
            self.s3 = boto3.client("s3", region_name=self.region)
            self._client_error_cls = client_error_cls

        should_configure = (
            auto_configure_bucket
            if auto_configure_bucket is not None
            else _env_flag("S3_AUTO_CONFIGURE_BUCKET", default=False)
        )
        if should_configure:
            self.configure_bucket_versioning_and_lifecycle()

    def _docs_prefix(self, doc_id: Optional[str] = None) -> str:
        base = f"{self.key_prefix}/docs" if self.key_prefix else "docs"
        if doc_id is None:
            return f"{base}/"
        return f"{base}/{_safe_segment(doc_id, 'doc')}/"

    def _archive_prefix(self, state: str, doc_id: str) -> str:
        base = f"{self.key_prefix}/archive" if self.key_prefix else "archive"
        return f"{base}/{state.lower()}/{_safe_segment(doc_id, 'doc')}/"

    def _object_key(self, doc_id: str, version: str, filename: str) -> str:
        clean_v = _norm_version(version)
        clean_f = Path(filename or "document.bin").name
        return (
            f"{self._docs_prefix(doc_id)}"
            f"v{_safe_segment(clean_v, '1.0')}_{_safe_segment(clean_f, 'file')}"
        )

    def configure_bucket_versioning_and_lifecycle(self) -> None:
        """Enable S3 Object Versioning and configure Glacier/Deep Archive lifecycle transitions."""
        try:
            self.s3.put_bucket_versioning(
                Bucket=self.bucket_name,
                VersioningConfiguration={"Status": "Enabled"},
            )
        except Exception as exc:
            logger.warning("Could not configure S3 bucket versioning on %s: %s", self.bucket_name, exc)

        archive_base = f"{self.key_prefix}/archive/" if self.key_prefix else "archive/"
        lifecycle_rules = [
            {
                "ID": "truthguard-transition-superseded-tagged",
                "Status": "Enabled",
                "Filter": {"Tag": {"Key": "lifecycle_state", "Value": "SUPERSEDED"}},
                "Transitions": [
                    {
                        "Days": self.archive_transition_days,
                        "StorageClass": self.archive_storage_class,
                    }
                ],
                "NoncurrentVersionTransitions": [
                    {
                        "NoncurrentDays": self.archive_transition_days,
                        "StorageClass": self.archive_storage_class,
                    }
                ],
            },
            {
                "ID": "truthguard-transition-archived-prefix",
                "Status": "Enabled",
                "Filter": {"Prefix": archive_base},
                "Transitions": [
                    {
                        "Days": self.archive_transition_days,
                        "StorageClass": self.archive_storage_class,
                    }
                ],
            },
        ]
        try:
            self.s3.put_bucket_lifecycle_configuration(
                Bucket=self.bucket_name,
                LifecycleConfiguration={"Rules": lifecycle_rules},
            )
        except Exception as exc:
            logger.warning("Could not configure S3 lifecycle rules on %s: %s", self.bucket_name, exc)

    def save_document(
        self,
        doc_id: str,
        filename: str,
        content: bytes,
        version: str = "1.0",
        effective_date: str = "",
        scope: str = "GLOBAL",
        lifecycle_state: str = "ACTIVE",
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> StoredDocument:
        if lifecycle_state not in VALID_LIFECYCLE_STATES:
            raise ValueError(f"Invalid lifecycle_state: {lifecycle_state}")

        clean_doc_id = (doc_id or Path(filename).stem or "unnamed_doc").strip()
        clean_filename = Path(filename or "document.bin").name
        clean_version = _norm_version(version)
        clean_scope = (scope or "GLOBAL").strip() or "GLOBAL"
        clean_date = (effective_date or "").strip()
        digest = hashlib.sha256(content).hexdigest()
        key = self._object_key(clean_doc_id, clean_version, clean_filename)

        s3_metadata = {
            "doc_id": _ascii_meta_val(clean_doc_id),
            "filename": _ascii_meta_val(clean_filename),
            "version": _ascii_meta_val(clean_version),
            "effective_date": _ascii_meta_val(clean_date),
            "scope": _ascii_meta_val(clean_scope),
            "lifecycle_state": _ascii_meta_val(lifecycle_state),
            "sha256": _ascii_meta_val(digest),
        }
        tags_query = urlencode({
            "doc_id": clean_doc_id[:128],
            "version": clean_version[:64],
            "lifecycle_state": lifecycle_state,
        })

        resp = self.s3.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=content,
            Metadata=s3_metadata,
            Tagging=tags_query,
        )

        merged_extra = dict(extra_metadata or {})
        merged_extra["s3_bucket"] = self.bucket_name
        merged_extra["s3_key"] = key
        if resp and resp.get("VersionId"):
            merged_extra["s3_version_id"] = resp["VersionId"]

        return StoredDocument(
            doc_id=clean_doc_id,
            filename=clean_filename,
            uri=f"s3://{self.bucket_name}/{key}",
            version=clean_version,
            effective_date=clean_date,
            scope=clean_scope,
            lifecycle_state=lifecycle_state,
            sha256=digest,
            extra_metadata=merged_extra,
        )

    def _list_keys_for_doc(self, doc_id: str) -> List[str]:
        prefix = self._docs_prefix(doc_id)
        keys: List[str] = []
        continuation: Optional[str] = None
        while True:
            kwargs: Dict[str, Any] = {"Bucket": self.bucket_name, "Prefix": prefix}
            if continuation:
                kwargs["ContinuationToken"] = continuation
            resp = self.s3.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []):
                key = obj.get("Key")
                if key and not key.endswith("/"):
                    keys.append(key)
            if not resp.get("IsTruncated"):
                break
            continuation = resp.get("NextContinuationToken")
        return sorted(keys)

    def _select_keys_by_version(self, keys: List[str], version: Optional[str]) -> List[str]:
        if not keys or version is None:
            return keys
        norm_v = _safe_segment(_norm_version(version), "1.0")
        prefix_token = f"/v{norm_v}_"
        matched = [k for k in keys if prefix_token in k]
        return matched

    def get_document_bytes(
        self,
        doc_id: str,
        version: Optional[str] = None,
        version_id: Optional[str] = None,
    ) -> bytes:
        keys = self._list_keys_for_doc(doc_id)
        matched = self._select_keys_by_version(keys, version)
        if not matched:
            raise FileNotFoundError(
                f"Document '{doc_id}'"
                + (f" (version {version})" if version is not None else "")
                + f" not found in s3://{self.bucket_name}."
            )

        target_key = matched[-1]
        get_kwargs: Dict[str, Any] = {"Bucket": self.bucket_name, "Key": target_key}
        if version_id:
            get_kwargs["VersionId"] = version_id
        resp = self.s3.get_object(**get_kwargs)
        body = resp["Body"]
        return body.read() if hasattr(body, "read") else bytes(body)

    def _read_tag_map(self, key: str) -> Dict[str, str]:
        try:
            resp = self.s3.get_object_tagging(Bucket=self.bucket_name, Key=key)
            return {
                t["Key"]: t["Value"]
                for t in resp.get("TagSet", [])
                if "Key" in t and "Value" in t
            }
        except Exception:
            return {}

    def _build_stored_doc_from_s3(self, key: str) -> StoredDocument:
        head = self.s3.head_object(Bucket=self.bucket_name, Key=key)
        meta = dict(head.get("Metadata") or {})
        tags = self._read_tag_map(key)

        filename = meta.get("filename") or Path(key).name
        doc_id = meta.get("doc_id") or tags.get("doc_id") or Path(key).parent.name
        version = meta.get("version") or tags.get("version") or "1.0"
        lifecycle_state = (
            tags.get("lifecycle_state")
            or meta.get("lifecycle_state")
            or "ACTIVE"
        )

        extra: Dict[str, Any] = {
            "s3_bucket": self.bucket_name,
            "s3_key": key,
        }
        if head.get("VersionId"):
            extra["s3_version_id"] = head["VersionId"]
        if tags:
            extra["s3_tags"] = tags

        return StoredDocument(
            doc_id=doc_id,
            filename=filename,
            uri=f"s3://{self.bucket_name}/{key}",
            version=version,
            effective_date=meta.get("effective_date", ""),
            scope=meta.get("scope", "GLOBAL"),
            lifecycle_state=lifecycle_state,
            sha256=meta.get("sha256", ""),
            extra_metadata=extra,
        )

    def set_lifecycle_state(
        self,
        doc_id: str,
        lifecycle_state: str,
        version: Optional[str] = None,
    ) -> Optional[StoredDocument]:
        if lifecycle_state not in VALID_LIFECYCLE_STATES:
            raise ValueError(f"Invalid lifecycle_state: {lifecycle_state}")

        keys = self._list_keys_for_doc(doc_id)
        matched = self._select_keys_by_version(keys, version)
        if not matched:
            return None

        updated_doc: Optional[StoredDocument] = None
        for key in matched:
            head = self.s3.head_object(Bucket=self.bucket_name, Key=key)
            meta = dict(head.get("Metadata") or {})
            meta["lifecycle_state"] = lifecycle_state
            clean_doc_id = meta.get("doc_id") or doc_id
            clean_ver = meta.get("version") or (version or "1.0")

            # Preserve historical object via non-destructive copy to archive prefix when superseded/archived
            archive_key: Optional[str] = None
            if lifecycle_state in {"SUPERSEDED", "ARCHIVED"}:
                archive_key = f"{self._archive_prefix(lifecycle_state, clean_doc_id)}{Path(key).name}"
                self.s3.copy_object(
                    Bucket=self.bucket_name,
                    Key=archive_key,
                    CopySource={"Bucket": self.bucket_name, "Key": key},
                    Metadata={k: _ascii_meta_val(v) for k, v in meta.items()},
                    MetadataDirective="REPLACE",
                )
                self.s3.put_object_tagging(
                    Bucket=self.bucket_name,
                    Key=archive_key,
                    Tagging={
                        "TagSet": [
                            {"Key": "doc_id", "Value": clean_doc_id[:128]},
                            {"Key": "version", "Value": _norm_version(clean_ver)[:64]},
                            {"Key": "lifecycle_state", "Value": lifecycle_state},
                        ]
                    },
                )

            # Update canonical key metadata & tags without deleting historical versions
            copy_resp = self.s3.copy_object(
                Bucket=self.bucket_name,
                Key=key,
                CopySource={"Bucket": self.bucket_name, "Key": key},
                Metadata={k: _ascii_meta_val(v) for k, v in meta.items()},
                MetadataDirective="REPLACE",
            )
            self.s3.put_object_tagging(
                Bucket=self.bucket_name,
                Key=key,
                Tagging={
                    "TagSet": [
                        {"Key": "doc_id", "Value": clean_doc_id[:128]},
                        {"Key": "version", "Value": _norm_version(clean_ver)[:64]},
                        {"Key": "lifecycle_state", "Value": lifecycle_state},
                    ]
                },
            )

            updated_doc = self._build_stored_doc_from_s3(key)
            if copy_resp and copy_resp.get("VersionId"):
                updated_doc.extra_metadata["s3_version_id"] = copy_resp["VersionId"]
            if archive_key:
                updated_doc.extra_metadata["archive_uri"] = f"s3://{self.bucket_name}/{archive_key}"

        return updated_doc

    def list_documents(self, include_archived: bool = True) -> List[StoredDocument]:
        prefix = self._docs_prefix()
        keys: List[str] = []
        continuation: Optional[str] = None
        while True:
            kwargs: Dict[str, Any] = {"Bucket": self.bucket_name, "Prefix": prefix}
            if continuation:
                kwargs["ContinuationToken"] = continuation
            resp = self.s3.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []):
                key = obj.get("Key")
                if key and not key.endswith("/"):
                    keys.append(key)
            if not resp.get("IsTruncated"):
                break
            continuation = resp.get("NextContinuationToken")

        results: List[StoredDocument] = []
        for key in sorted(keys):
            doc = self._build_stored_doc_from_s3(key)
            if not include_archived and doc.lifecycle_state == "ARCHIVED":
                continue
            results.append(doc)
        return results


# ---------------------------------------------------------------------------
# S3 Graph Snapshot Store
# ---------------------------------------------------------------------------


class S3GraphSnapshotStore(GraphSnapshotStore):
    """Amazon S3 implementation of GraphSnapshotStore for arbitrary-size JSON snapshots."""

    def __init__(
        self,
        bucket_name: Optional[str] = None,
        region: Optional[str] = None,
        snapshot_prefix: Optional[str] = None,
        s3_client: Any = None,
    ):
        resolved_bucket = (
            bucket_name
            or os.environ.get("S3_POLICY_BUCKET")
            or os.environ.get("AWS_S3_BUCKET")
            or ""
        ).strip()
        if not resolved_bucket:
            raise ValueError(
                "S3_POLICY_BUCKET environment variable (or bucket_name) is required for S3GraphSnapshotStore."
            )

        self.bucket_name = resolved_bucket
        self.region = _get_aws_region(region)
        self.snapshot_prefix = (
            snapshot_prefix
            or os.environ.get("S3_GRAPH_SNAPSHOT_PREFIX")
            or "snapshots/graph"
        ).strip("/")

        if s3_client is not None:
            self.s3 = s3_client
        else:
            boto3, _ = _import_boto3()
            self.s3 = boto3.client("s3", region_name=self.region)

    def _snapshot_key(self, snapshot_id: str) -> str:
        safe_id = _safe_segment(snapshot_id, "latest")
        if self.snapshot_prefix:
            return f"{self.snapshot_prefix}/{safe_id}.json"
        return f"{safe_id}.json"

    def save_snapshot(
        self,
        snapshot_data: Dict[str, Any],
        snapshot_id: str = "latest",
    ) -> str:
        payload = dict(snapshot_data)
        payload.setdefault("saved_at", _utc_now_iso())
        payload["snapshot_id"] = snapshot_id

        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        target_key = self._snapshot_key(snapshot_id)
        self.s3.put_object(
            Bucket=self.bucket_name,
            Key=target_key,
            Body=body,
            Metadata={
                "snapshot_id": _ascii_meta_val(snapshot_id),
                "node_count": _ascii_meta_val(payload.get("node_count", 0)),
                "edge_count": _ascii_meta_val(payload.get("edge_count", 0)),
            },
        )

        latest_key = self._snapshot_key("latest")
        if target_key != latest_key:
            self.s3.put_object(
                Bucket=self.bucket_name,
                Key=latest_key,
                Body=body,
                Metadata={
                    "snapshot_id": "latest",
                    "alias_of": _ascii_meta_val(snapshot_id),
                },
            )

        return f"s3://{self.bucket_name}/{target_key}"

    def load_snapshot(self, snapshot_id: str = "latest") -> Optional[Dict[str, Any]]:
        key = self._snapshot_key(snapshot_id)
        try:
            resp = self.s3.get_object(Bucket=self.bucket_name, Key=key)
            body = resp["Body"]
            raw_bytes = body.read() if hasattr(body, "read") else bytes(body)
            data = json.loads(raw_bytes.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def list_snapshots(self) -> List[str]:
        prefix = f"{self.snapshot_prefix}/" if self.snapshot_prefix else ""
        ids: List[str] = []
        continuation: Optional[str] = None
        while True:
            kwargs: Dict[str, Any] = {"Bucket": self.bucket_name, "Prefix": prefix}
            if continuation:
                kwargs["ContinuationToken"] = continuation
            resp = self.s3.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []):
                key = obj.get("Key", "")
                if key.endswith(".json"):
                    ids.append(Path(key).stem)
            if not resp.get("IsTruncated"):
                break
            continuation = resp.get("NextContinuationToken")
        return sorted(set(ids))


# ---------------------------------------------------------------------------
# DynamoDB Graph Snapshot Store
# ---------------------------------------------------------------------------


class DynamoDBGraphSnapshotStore(GraphSnapshotStore):
    """Amazon DynamoDB implementation of GraphSnapshotStore."""

    def __init__(
        self,
        table_name: Optional[str] = None,
        region: Optional[str] = None,
        auto_create_table: Optional[bool] = None,
        dynamodb_resource: Any = None,
    ):
        self.table_name = (
            table_name
            or os.environ.get("DYNAMODB_SNAPSHOTS_TABLE")
            or "truthguard_graph_snapshots"
        ).strip()
        self.region = _get_aws_region(region)

        if dynamodb_resource is not None:
            self.dynamodb = dynamodb_resource
        else:
            boto3, _ = _import_boto3()
            self.dynamodb = boto3.resource("dynamodb", region_name=self.region)

        should_create = (
            auto_create_table
            if auto_create_table is not None
            else _env_flag("DYNAMODB_AUTO_CREATE_TABLES", default=False)
        )
        if should_create:
            self.ensure_table()

        self.table = self.dynamodb.Table(self.table_name)

    def ensure_table(self) -> None:
        """Create the snapshots table if it does not already exist."""
        try:
            self.dynamodb.create_table(
                TableName=self.table_name,
                KeySchema=[{"AttributeName": "snapshot_id", "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": "snapshot_id", "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            )
        except Exception as exc:
            if "ResourceInUseException" not in type(exc).__name__ and "ResourceInUseException" not in str(exc):
                logger.warning("DynamoDB snapshot table ensure failed: %s", exc)

    def save_snapshot(
        self,
        snapshot_data: Dict[str, Any],
        snapshot_id: str = "latest",
    ) -> str:
        saved_at = _utc_now_iso()
        payload = dict(snapshot_data)
        payload["saved_at"] = payload.get("saved_at") or saved_at
        payload["snapshot_id"] = snapshot_id

        safe_payload = to_dynamodb_safe(payload)
        self.table.put_item(
            Item={
                "snapshot_id": snapshot_id,
                "saved_at": saved_at,
                "node_count": int(payload.get("node_count", len(payload.get("nodes", [])))),
                "edge_count": int(payload.get("edge_count", len(payload.get("edges", [])))),
                "snapshot_data": safe_payload,
            }
        )

        if snapshot_id != "latest":
            latest_payload = dict(payload)
            latest_payload["snapshot_id"] = "latest"
            latest_payload["alias_of"] = snapshot_id
            self.table.put_item(
                Item={
                    "snapshot_id": "latest",
                    "saved_at": saved_at,
                    "node_count": int(payload.get("node_count", len(payload.get("nodes", [])))),
                    "edge_count": int(payload.get("edge_count", len(payload.get("edges", [])))),
                    "snapshot_data": to_dynamodb_safe(latest_payload),
                }
            )

        return f"dynamodb://{self.table_name}/{snapshot_id}"

    def load_snapshot(self, snapshot_id: str = "latest") -> Optional[Dict[str, Any]]:
        resp = self.table.get_item(Key={"snapshot_id": snapshot_id})
        item = resp.get("Item")
        if not item:
            return None
        raw_snapshot = item.get("snapshot_data")
        if isinstance(raw_snapshot, str):
            try:
                return json.loads(raw_snapshot)
            except json.JSONDecodeError:
                return None
        if isinstance(raw_snapshot, dict):
            return from_dynamodb_safe(raw_snapshot)
        return None

    def list_snapshots(self) -> List[str]:
        ids: List[str] = []
        scan_kwargs: Dict[str, Any] = {"ProjectionExpression": "snapshot_id"}
        while True:
            resp = self.table.scan(**scan_kwargs)
            for item in resp.get("Items", []):
                sid = item.get("snapshot_id")
                if sid:
                    ids.append(str(sid))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key
        return sorted(ids)


# ---------------------------------------------------------------------------
# DynamoDB Metadata & Audit Store
# ---------------------------------------------------------------------------


class DynamoDBMetadataAuditStore(MetadataAuditStore):
    """Amazon DynamoDB implementation of MetadataAuditStore."""

    def __init__(
        self,
        metadata_table_name: Optional[str] = None,
        audit_table_name: Optional[str] = None,
        region: Optional[str] = None,
        auto_create_tables: Optional[bool] = None,
        dynamodb_resource: Any = None,
    ):
        self.metadata_table_name = (
            metadata_table_name
            or os.environ.get("DYNAMODB_METADATA_TABLE")
            or "truthguard_policy_metadata"
        ).strip()
        self.audit_table_name = (
            audit_table_name
            or os.environ.get("DYNAMODB_AUDIT_TABLE")
            or "truthguard_audit_logs"
        ).strip()
        self.region = _get_aws_region(region)

        if dynamodb_resource is not None:
            self.dynamodb = dynamodb_resource
        else:
            boto3, _ = _import_boto3()
            self.dynamodb = boto3.resource("dynamodb", region_name=self.region)

        should_create = (
            auto_create_tables
            if auto_create_tables is not None
            else _env_flag("DYNAMODB_AUTO_CREATE_TABLES", default=False)
        )
        if should_create:
            self.ensure_tables()

        self.metadata_table = self.dynamodb.Table(self.metadata_table_name)
        self.audit_table = self.dynamodb.Table(self.audit_table_name)

    def ensure_tables(self) -> None:
        """Create metadata and audit tables if they do not already exist."""
        table_specs = [
            {
                "TableName": self.metadata_table_name,
                "KeySchema": [{"AttributeName": "doc_id", "KeyType": "HASH"}],
                "AttributeDefinitions": [{"AttributeName": "doc_id", "AttributeType": "S"}],
                "BillingMode": "PAY_PER_REQUEST",
            },
            {
                "TableName": self.audit_table_name,
                "KeySchema": [{"AttributeName": "audit_id", "KeyType": "HASH"}],
                "AttributeDefinitions": [
                    {"AttributeName": "audit_id", "AttributeType": "S"},
                    {"AttributeName": "verdict", "AttributeType": "S"},
                    {"AttributeName": "created_at", "AttributeType": "S"},
                ],
                "GlobalSecondaryIndexes": [
                    {
                        "IndexName": "verdict-created_at-index",
                        "KeySchema": [
                            {"AttributeName": "verdict", "KeyType": "HASH"},
                            {"AttributeName": "created_at", "KeyType": "RANGE"},
                        ],
                        "Projection": {"ProjectionType": "ALL"},
                    }
                ],
                "BillingMode": "PAY_PER_REQUEST",
            },
        ]
        for spec in table_specs:
            try:
                self.dynamodb.create_table(**spec)
            except Exception as exc:
                if "ResourceInUseException" not in type(exc).__name__ and "ResourceInUseException" not in str(exc):
                    logger.warning("DynamoDB table ensure failed for %s: %s", spec["TableName"], exc)

    def upsert_policy_metadata(self, doc: StoredDocument) -> None:
        item = {
            "doc_id": doc.doc_id,
            "filename": doc.filename,
            "uri": doc.uri,
            "version": doc.version,
            "effective_date": doc.effective_date,
            "scope": doc.scope,
            "lifecycle_state": doc.lifecycle_state,
            "sha256": doc.sha256,
            "extra_metadata": to_dynamodb_safe(doc.extra_metadata or {}),
            "updated_at": _utc_now_iso(),
        }
        self.metadata_table.put_item(Item=item)

    def get_policy_metadata(self, doc_id: str) -> Optional[Dict[str, Any]]:
        resp = self.metadata_table.get_item(Key={"doc_id": doc_id})
        item = resp.get("Item")
        if not item:
            return None
        return from_dynamodb_safe(item)

    def append_audit_record(self, record: AuditRecord) -> AuditRecord:
        if record.event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"Invalid event_type: {record.event_type}")
        if record.verdict not in VALID_VERDICTS:
            raise ValueError(f"Invalid verdict: {record.verdict}")

        audit_id = record.audit_id or uuid.uuid4().hex
        created_at = record.created_at or _utc_now_iso()
        persisted = AuditRecord(
            audit_id=audit_id,
            event_type=record.event_type,
            verdict=record.verdict,
            doc_ids=list(record.doc_ids or []),
            query_text=record.query_text or "",
            payload=dict(record.payload or {}),
            created_at=created_at,
        )

        item: Dict[str, Any] = {
            "audit_id": persisted.audit_id,
            "event_type": persisted.event_type,
            "doc_ids": persisted.doc_ids,
            "query_text": persisted.query_text,
            "payload": to_dynamodb_safe(persisted.payload),
            "created_at": persisted.created_at,
        }
        if persisted.verdict is not None:
            item["verdict"] = persisted.verdict

        self.audit_table.put_item(Item=item)
        return persisted

    def list_audit_records(
        self,
        limit: int = 100,
        verdict: Optional[str] = None,
    ) -> List[AuditRecord]:
        safe_limit = max(1, int(limit))
        items: List[Dict[str, Any]] = []

        if verdict is not None:
            # Prefer GSI query when configured; fall back to filtered scan otherwise
            used_query = False
            try:
                from boto3.dynamodb.conditions import Key

                resp = self.audit_table.query(
                    IndexName="verdict-created_at-index",
                    KeyConditionExpression=Key("verdict").eq(verdict),
                    ScanIndexForward=False,
                    Limit=safe_limit,
                )
                items = list(resp.get("Items", []))
                used_query = True
            except Exception:
                used_query = False

            if not used_query:
                scan_kwargs: Dict[str, Any] = {}
                try:
                    from boto3.dynamodb.conditions import Attr

                    scan_kwargs["FilterExpression"] = Attr("verdict").eq(verdict)
                except Exception:
                    pass
                while True:
                    resp = self.audit_table.scan(**scan_kwargs)
                    for raw_item in resp.get("Items", []):
                        if raw_item.get("verdict") == verdict:
                            items.append(raw_item)
                    last_key = resp.get("LastEvaluatedKey")
                    if not last_key or len(items) >= safe_limit:
                        break
                    scan_kwargs["ExclusiveStartKey"] = last_key
        else:
            scan_kwargs = {}
            while True:
                resp = self.audit_table.scan(**scan_kwargs)
                items.extend(resp.get("Items", []))
                last_key = resp.get("LastEvaluatedKey")
                if not last_key:
                    break
                scan_kwargs["ExclusiveStartKey"] = last_key

        decoded_items = [from_dynamodb_safe(it) for it in items]
        decoded_items.sort(key=lambda it: str(it.get("created_at", "")), reverse=True)

        records: List[AuditRecord] = []
        for row in decoded_items[:safe_limit]:
            records.append(
                AuditRecord(
                    audit_id=str(row.get("audit_id", "")),
                    event_type=str(row.get("event_type", "QUERY_VERDICT")),
                    verdict=row.get("verdict"),
                    doc_ids=list(row.get("doc_ids") or []),
                    query_text=str(row.get("query_text") or ""),
                    payload=dict(row.get("payload") or {}),
                    created_at=str(row.get("created_at") or ""),
                )
            )
        return records
