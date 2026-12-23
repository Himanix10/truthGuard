"""Abstract storage interfaces and data models for TruthGuard-Chronos."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

LifecycleState = Literal["ACTIVE", "SUPERSEDED", "ARCHIVED"]
AuditEventType = Literal["INGESTION", "QUERY_VERDICT", "ESCALATION", "ERROR"]
VerdictType = Optional[Literal["RESOLVED", "CONFLICT", "ABSTAIN"]]

VALID_LIFECYCLE_STATES = {"ACTIVE", "SUPERSEDED", "ARCHIVED"}
VALID_EVENT_TYPES = {"INGESTION", "QUERY_VERDICT", "ESCALATION", "ERROR"}
VALID_VERDICTS = {"RESOLVED", "CONFLICT", "ABSTAIN", None}


@dataclass
class StoredDocument:
    """Represents a stored policy document and its lifecycle metadata."""

    doc_id: str
    filename: str
    uri: str
    version: str
    effective_date: str
    scope: str
    lifecycle_state: str = "ACTIVE"
    sha256: str = ""
    extra_metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AuditRecord:
    """Represents an immutable ingestion, verdict, escalation, or error audit entry."""

    audit_id: str
    event_type: str
    verdict: Optional[str] = None
    doc_ids: List[str] = field(default_factory=list)
    query_text: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)
    created_at: str = ""


class DocumentStore(ABC):
    """Abstract store for raw policy document bytes and lifecycle states."""

    @abstractmethod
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
        """Persist document bytes and metadata, returning the stored descriptor."""

    @abstractmethod
    def get_document_bytes(self, doc_id: str, version: Optional[str] = None) -> bytes:
        """Retrieve raw bytes for a stored document (latest or specified version)."""

    @abstractmethod
    def set_lifecycle_state(
        self,
        doc_id: str,
        lifecycle_state: str,
        version: Optional[str] = None,
    ) -> Optional[StoredDocument]:
        """Update lifecycle state (ACTIVE | SUPERSEDED | ARCHIVED) without deleting bytes."""

    @abstractmethod
    def list_documents(self, include_archived: bool = True) -> List[StoredDocument]:
        """List stored document records, optionally excluding ARCHIVED entries."""


class GraphSnapshotStore(ABC):
    """Abstract store for serialized TPCG graph snapshots."""

    @abstractmethod
    def save_snapshot(
        self,
        snapshot_data: Dict[str, Any],
        snapshot_id: str = "latest",
    ) -> str:
        """Persist a graph snapshot and return its storage identifier/URI."""

    @abstractmethod
    def load_snapshot(self, snapshot_id: str = "latest") -> Optional[Dict[str, Any]]:
        """Load a serialized graph snapshot by ID, or None if not found."""

    @abstractmethod
    def list_snapshots(self) -> List[str]:
        """List available snapshot IDs."""


class MetadataAuditStore(ABC):
    """Abstract store for policy metadata records and query/verdict audit trails."""

    @abstractmethod
    def upsert_policy_metadata(self, doc: StoredDocument) -> None:
        """Insert or update metadata for a policy document."""

    @abstractmethod
    def get_policy_metadata(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """Fetch stored metadata dictionary for doc_id, or None if missing."""

    @abstractmethod
    def append_audit_record(self, record: AuditRecord) -> AuditRecord:
        """Append an audit record to the persistent audit log."""

    @abstractmethod
    def list_audit_records(
        self,
        limit: int = 100,
        verdict: Optional[str] = None,
    ) -> List[AuditRecord]:
        """Return recent audit records, optionally filtered by verdict."""
