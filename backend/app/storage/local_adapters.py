"""Zero-config local filesystem and SQLite storage adapters for TruthGuard-Chronos."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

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

DEFAULT_LOCAL_STORE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "local_store"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_segment(value: str, fallback: str = "unknown") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._\-]", "_", (value or "").strip())
    return cleaned or fallback


def _norm_version(version: Optional[str]) -> str:
    clean = (version or "1.0").strip().lstrip("vV")
    return clean or "1.0"


class LocalDocumentStore(DocumentStore):
    """Stores raw document bytes under `<base_dir>/docs/<doc_id>/v<version>_<filename>`."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = Path(base_dir or DEFAULT_LOCAL_STORE_DIR)
        self.docs_root = self.base_dir / "docs"
        self.docs_root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.docs_root / "_index.json"

    def _load_index(self) -> List[Dict[str, Any]]:
        if not self.index_path.exists():
            return []
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("documents"), list):
                return data["documents"]
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save_index(self, entries: List[Dict[str, Any]]) -> None:
        self.index_path.write_text(
            json.dumps({"documents": entries}, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _to_stored_doc(entry: Dict[str, Any]) -> StoredDocument:
        return StoredDocument(
            doc_id=entry["doc_id"],
            filename=entry["filename"],
            uri=entry["uri"],
            version=entry["version"],
            effective_date=entry.get("effective_date", ""),
            scope=entry.get("scope", "GLOBAL"),
            lifecycle_state=entry.get("lifecycle_state", "ACTIVE"),
            sha256=entry.get("sha256", ""),
            extra_metadata=dict(entry.get("extra_metadata") or {}),
        )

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

        safe_doc_dir = self.docs_root / _safe_segment(clean_doc_id, "doc")
        safe_doc_dir.mkdir(parents=True, exist_ok=True)
        target_name = f"v{_safe_segment(clean_version, '1.0')}_{_safe_segment(clean_filename, 'file')}"
        target_path = safe_doc_dir / target_name
        target_path.write_bytes(content)

        digest = hashlib.sha256(content).hexdigest()
        doc = StoredDocument(
            doc_id=clean_doc_id,
            filename=clean_filename,
            uri=str(target_path),
            version=clean_version,
            effective_date=clean_date,
            scope=clean_scope,
            lifecycle_state=lifecycle_state,
            sha256=digest,
            extra_metadata=dict(extra_metadata or {}),
        )

        entries = self._load_index()
        record_dict = asdict(doc)
        record_dict["updated_at"] = _utc_now_iso()

        replaced = False
        for idx, existing in enumerate(entries):
            if (
                existing.get("doc_id") == clean_doc_id
                and existing.get("version") == clean_version
                and existing.get("filename") == clean_filename
            ):
                entries[idx] = record_dict
                replaced = True
                break
        if not replaced:
            entries.append(record_dict)

        self._save_index(entries)
        return doc

    def get_document_bytes(self, doc_id: str, version: Optional[str] = None) -> bytes:
        entries = self._load_index()
        matches = [e for e in entries if e.get("doc_id") == doc_id]
        if version is not None:
            norm_v = _norm_version(version)
            matches = [e for e in matches if _norm_version(e.get("version")) == norm_v]

        if not matches:
            raise FileNotFoundError(
                f"Document '{doc_id}'"
                + (f" (version {version})" if version is not None else "")
                + " not found in LocalDocumentStore."
            )

        selected = matches[-1]
        file_path = Path(selected["uri"])
        if not file_path.exists():
            raise FileNotFoundError(f"Stored file missing on disk: {file_path}")
        return file_path.read_bytes()

    def set_lifecycle_state(
        self,
        doc_id: str,
        lifecycle_state: str,
        version: Optional[str] = None,
    ) -> Optional[StoredDocument]:
        if lifecycle_state not in VALID_LIFECYCLE_STATES:
            raise ValueError(f"Invalid lifecycle_state: {lifecycle_state}")

        entries = self._load_index()
        updated_entry: Optional[Dict[str, Any]] = None
        norm_v = _norm_version(version) if version is not None else None

        for entry in entries:
            if entry.get("doc_id") != doc_id:
                continue
            if norm_v is not None and _norm_version(entry.get("version")) != norm_v:
                continue
            entry["lifecycle_state"] = lifecycle_state
            entry["updated_at"] = _utc_now_iso()
            updated_entry = entry

        if updated_entry is None:
            return None

        self._save_index(entries)
        return self._to_stored_doc(updated_entry)

    def list_documents(self, include_archived: bool = True) -> List[StoredDocument]:
        entries = self._load_index()
        results: List[StoredDocument] = []
        for entry in entries:
            if not include_archived and entry.get("lifecycle_state") == "ARCHIVED":
                continue
            results.append(self._to_stored_doc(entry))
        return results


class LocalGraphSnapshotStore(GraphSnapshotStore):
    """Persists TPCG graph JSON snapshots under `<base_dir>/snapshots/`."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = Path(base_dir or DEFAULT_LOCAL_STORE_DIR)
        self.snapshots_dir = self.base_dir / "snapshots"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    def _snapshot_path(self, snapshot_id: str) -> Path:
        safe_id = _safe_segment(snapshot_id, "latest")
        return self.snapshots_dir / f"{safe_id}.json"

    def save_snapshot(
        self,
        snapshot_data: Dict[str, Any],
        snapshot_id: str = "latest",
    ) -> str:
        payload = dict(snapshot_data)
        payload.setdefault("saved_at", _utc_now_iso())
        payload["snapshot_id"] = snapshot_id

        serialized = json.dumps(payload, indent=2, ensure_ascii=False)
        target_path = self._snapshot_path(snapshot_id)
        target_path.write_text(serialized, encoding="utf-8")

        # Always keep latest.json synchronized
        latest_path = self._snapshot_path("latest")
        if target_path != latest_path:
            latest_path.write_text(serialized, encoding="utf-8")

        return str(target_path)

    def load_snapshot(self, snapshot_id: str = "latest") -> Optional[Dict[str, Any]]:
        target_path = self._snapshot_path(snapshot_id)
        if not target_path.exists():
            return None
        try:
            data = json.loads(target_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def list_snapshots(self) -> List[str]:
        return sorted(p.stem for p in self.snapshots_dir.glob("*.json") if p.is_file())


class SQLiteMetadataAuditStore(MetadataAuditStore):
    """SQLite-backed store for policy metadata and immutable verdict audit trails."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = Path(base_dir or DEFAULT_LOCAL_STORE_DIR)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.base_dir / "truthguard.db"
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS policy_metadata (
                    doc_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    uri TEXT NOT NULL,
                    version TEXT NOT NULL,
                    effective_date TEXT,
                    scope TEXT,
                    lifecycle_state TEXT NOT NULL,
                    sha256 TEXT,
                    extra_metadata TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    audit_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    verdict TEXT,
                    doc_ids TEXT NOT NULL,
                    query_text TEXT,
                    payload TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_verdict ON audit_logs (verdict)"
            )
            conn.commit()

    def upsert_policy_metadata(self, doc: StoredDocument) -> None:
        extra_json = json.dumps(doc.extra_metadata or {}, ensure_ascii=False)
        now_iso = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO policy_metadata (
                    doc_id, filename, uri, version, effective_date,
                    scope, lifecycle_state, sha256, extra_metadata, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    filename = excluded.filename,
                    uri = excluded.uri,
                    version = excluded.version,
                    effective_date = excluded.effective_date,
                    scope = excluded.scope,
                    lifecycle_state = excluded.lifecycle_state,
                    sha256 = excluded.sha256,
                    extra_metadata = excluded.extra_metadata,
                    updated_at = excluded.updated_at
                """,
                (
                    doc.doc_id,
                    doc.filename,
                    doc.uri,
                    doc.version,
                    doc.effective_date,
                    doc.scope,
                    doc.lifecycle_state,
                    doc.sha256,
                    extra_json,
                    now_iso,
                ),
            )
            conn.commit()

    def get_policy_metadata(self, doc_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM policy_metadata WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        try:
            result["extra_metadata"] = json.loads(result.get("extra_metadata") or "{}")
        except json.JSONDecodeError:
            result["extra_metadata"] = {}
        return result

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

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    audit_id, event_type, verdict, doc_ids, query_text, payload, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    persisted.audit_id,
                    persisted.event_type,
                    persisted.verdict,
                    json.dumps(persisted.doc_ids, ensure_ascii=False),
                    persisted.query_text,
                    json.dumps(persisted.payload, ensure_ascii=False),
                    persisted.created_at,
                ),
            )
            conn.commit()
        return persisted

    def list_audit_records(
        self,
        limit: int = 100,
        verdict: Optional[str] = None,
    ) -> List[AuditRecord]:
        safe_limit = max(1, int(limit))
        with self._connect() as conn:
            if verdict is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM audit_logs
                    WHERE verdict = ?
                    ORDER BY rowid DESC
                    LIMIT ?
                    """,
                    (verdict, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM audit_logs
                    ORDER BY rowid DESC
                    LIMIT ?
                    """,
                    (safe_limit,),
                ).fetchall()

        records: List[AuditRecord] = []
        for row in rows:
            try:
                doc_ids = json.loads(row["doc_ids"] or "[]")
            except json.JSONDecodeError:
                doc_ids = []
            try:
                payload = json.loads(row["payload"] or "{}")
            except json.JSONDecodeError:
                payload = {}
            records.append(
                AuditRecord(
                    audit_id=row["audit_id"],
                    event_type=row["event_type"],
                    verdict=row["verdict"],
                    doc_ids=doc_ids,
                    query_text=row["query_text"] or "",
                    payload=payload,
                    created_at=row["created_at"],
                )
            )
        return records
