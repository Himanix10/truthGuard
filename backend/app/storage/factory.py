"""Storage backend factory for TruthGuard-Chronos."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.storage.interfaces import DocumentStore, GraphSnapshotStore, MetadataAuditStore
from app.storage.local_adapters import (
    DEFAULT_LOCAL_STORE_DIR,
    LocalDocumentStore,
    LocalGraphSnapshotStore,
    SQLiteMetadataAuditStore,
)


@dataclass
class StorageBundle:
    """Bundled storage adapters wired into ingestion, graph, and arbitration layers."""

    documents: DocumentStore
    graph_snapshots: GraphSnapshotStore
    metadata_audit: MetadataAuditStore
    backend_name: str = "local"


def build_storage_bundle(base_dir: Optional[Path] = None) -> StorageBundle:
    """Instantiate storage adapters based on STORAGE_BACKEND (defaults to 'local')."""
    backend = (os.environ.get("STORAGE_BACKEND") or "local").strip().lower()

    if backend == "local":
        resolved_dir = Path(
            base_dir
            or os.environ.get("LOCAL_STORE_DIR")
            or DEFAULT_LOCAL_STORE_DIR
        )
        return StorageBundle(
            documents=LocalDocumentStore(base_dir=resolved_dir),
            graph_snapshots=LocalGraphSnapshotStore(base_dir=resolved_dir),
            metadata_audit=SQLiteMetadataAuditStore(base_dir=resolved_dir),
            backend_name="local",
        )

    if backend == "aws":
        from app.storage.aws_adapters import (
            DynamoDBGraphSnapshotStore,
            DynamoDBMetadataAuditStore,
            S3DocumentStore,
            S3GraphSnapshotStore,
        )

        snapshot_backend = (os.environ.get("GRAPH_SNAPSHOT_BACKEND") or "").strip().lower()
        has_s3_snapshot_prefix = bool((os.environ.get("S3_GRAPH_SNAPSHOT_PREFIX") or "").strip())
        if snapshot_backend == "s3" or (snapshot_backend != "dynamodb" and has_s3_snapshot_prefix):
            graph_snapshots: GraphSnapshotStore = S3GraphSnapshotStore()
        else:
            graph_snapshots = DynamoDBGraphSnapshotStore()

        return StorageBundle(
            documents=S3DocumentStore(),
            graph_snapshots=graph_snapshots,
            metadata_audit=DynamoDBMetadataAuditStore(),
            backend_name="aws",
        )

    raise ValueError(
        f"Unsupported STORAGE_BACKEND '{backend}'. "
        "Supported backends are 'local' (default) and 'aws'."
    )
