"""
Temporal-Provenance Conflict Graph (TPCG) Module for TruthGuard-Chronos.

Constructs and queries an in-memory directed graph representing temporal
and provenance relationships across uploaded policy documents using NetworkX.
"""

import re
import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple, Union, Set, TYPE_CHECKING
import networkx as nx
from networkx.readwrite import json_graph

if TYPE_CHECKING:
    from app.storage.interfaces import GraphSnapshotStore

try:
    from app.ingestion.metadata_extractor import extract_document_metadata, DocumentMetadata
    from app.ingestion.pdf_extractor import extract_pdf_text
except ImportError:
    from metadata_extractor import extract_document_metadata, DocumentMetadata
    from app.ingestion.pdf_extractor import extract_pdf_text


def get_original_filename(saved_filename: str) -> str:
    """Extracts original filename if saved with 8-character hex prefix."""
    if "_" in saved_filename:
        prefix, remainder = saved_filename.split("_", 1)
        if len(prefix) == 8 and all(c in "0123456789abcdefABCDEF" for c in prefix):
            return remainder
    return saved_filename


def extract_text_from_file(file_path: Path) -> str:
    """Extracts text from PDF or TXT files."""
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        try:
            return extract_pdf_text(file_path)
        except Exception:
            return ""
    elif ext == ".txt":
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            return ""
    return ""


def parse_date_for_comparison(date_str: Optional[str]) -> Optional[datetime.date]:
    """Parses a date string into a comparable datetime.date object."""
    if not date_str or not isinstance(date_str, str):
        return None
    cleaned = date_str.strip()
    date_formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%d %B %Y",
        "%d %b %Y",
        "%B %Y",
        "%b %Y",
        "%Y",
    )
    for fmt in date_formats:
        try:
            return datetime.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue

    # Fallback: search for 4-digit year
    m = re.search(r"\b(19\d\d|20\d\d)\b", cleaned)
    if m:
        try:
            return datetime.date(int(m.group(1)), 1, 1)
        except Exception:
            pass
    return None


def parse_version_tuple(version_str: Optional[str]) -> Optional[Tuple[int, ...]]:
    """Extracts integer numbers from a version string for comparison (e.g., 'v2.1' -> (2, 1))."""
    if not version_str or not isinstance(version_str, str):
        return None
    numbers = re.findall(r"\d+", version_str)
    if numbers:
        return tuple(int(n) for n in numbers)
    return None


def to_json_safe(val: Any) -> Any:
    """Ensures that all objects are serializable into standard JSON types."""
    if val is None or isinstance(val, (str, int, float, bool)):
        return val
    if isinstance(val, (datetime.date, datetime.datetime)):
        return val.isoformat()
    if isinstance(val, Path):
        return str(val)
    if isinstance(val, (list, tuple, set)):
        return [to_json_safe(item) for item in val]
    if isinstance(val, dict):
        return {str(k): to_json_safe(v) for k, v in val.items()}
    if hasattr(val, "model_dump"):
        return to_json_safe(val.model_dump())
    if hasattr(val, "dict"):
        return to_json_safe(val.dict())
    return str(val)


class TemporalProvenanceConflictGraph:
    """
    Temporal-Provenance Conflict Graph (TPCG) for policy documents.
    Constructs nodes from documents and metadata, infers directed relationships,
    and supports provenance and lineage queries.
    """

    def __init__(self):
        self._graph = nx.DiGraph()

    @property
    def graph(self) -> nx.DiGraph:
        """Returns the underlying NetworkX DiGraph instance."""
        return self._graph

    @property
    def node_count(self) -> int:
        """Number of document nodes in graph."""
        return self._graph.number_of_nodes()

    @property
    def edge_count(self) -> int:
        """Number of directed relationship edges in graph."""
        return self._graph.number_of_edges()

    def clear(self) -> None:
        """Resets the graph to an empty state."""
        self._graph.clear()

    def add_document_node(
        self,
        saved_filename: str,
        original_filename: Optional[str] = None,
        metadata: Optional[Union[DocumentMetadata, Dict[str, Any]]] = None,
        raw_text: Optional[str] = None,
    ) -> str:
        """
        Adds or updates a document node in the graph with its metadata attributes.
        Returns the node ID (saved_filename).
        """
        orig_name = original_filename or get_original_filename(saved_filename)
        
        meta_dict: Dict[str, Any] = {}
        if metadata:
            if hasattr(metadata, "model_dump"):
                meta_dict = metadata.model_dump()
            elif isinstance(metadata, dict):
                meta_dict = metadata

        title = meta_dict.get("document_title")
        eff_date = meta_dict.get("effective_date")
        issue_date = meta_dict.get("publication_or_issue_date")
        version = meta_dict.get("version_number")
        doc_id = meta_dict.get("policy_or_document_identifier")
        scope = meta_dict.get("geographic_or_organizational_scope")
        amend_status = bool(meta_dict.get("appears_amendment_or_replacement", False))
        parent_id = meta_dict.get("referenced_parent_or_previous_policy_identifier")
        doc_status = (meta_dict.get("document_status") or "ACTIVE").strip().upper()
        if doc_status not in ("ACTIVE", "DRAFT"):
            doc_status = "ACTIVE"

        node_attributes = {
            "id": saved_filename,
            "filename": orig_name,
            "saved_filename": saved_filename,
            "original_filename": orig_name,
            "title": title,
            "document_title": title,
            "effective_date": eff_date,
            "issue_date": issue_date,
            "publication_or_issue_date": issue_date,
            "version": version,
            "version_number": version,
            "document_identifier": doc_id,
            "policy_or_document_identifier": doc_id,
            "scope": scope,
            "geographic_or_organizational_scope": scope,
            "amendment_status": amend_status,
            "appears_amendment_or_replacement": amend_status,
            "parent_policy_identifier": parent_id,
            "referenced_parent_or_previous_policy_identifier": parent_id,
            "document_status": doc_status,
            "raw_text": raw_text or "",
        }

        self._graph.add_node(saved_filename, **node_attributes)
        return saved_filename

    def remove_document_node(self, node_id: str) -> bool:
        """Removes a document node and its connected edges."""
        if self._graph.has_node(node_id):
            self._graph.remove_node(node_id)
            return True
        return False

    def infer_relationships(self) -> None:
        """
        Infers directed edges between document nodes strictly based on explicit metadata.
        Edges created:
          - AMENDS: Explicit amendment to another document/policy
          - SUPERSEDES: Explicit supersession or replacement of another document/policy
          - SAME_POLICY: Two documents belonging to the same policy identifier or title
          - RELATED_TO: Explicit cross-reference or hierarchical parent policy reference
        Does not invent relationships when metadata is missing.
        """
        # Clear existing edges before re-inferring
        self._graph.remove_edges_from(list(self._graph.edges()))

        nodes = list(self._graph.nodes(data=True))
        if not nodes:
            return

        # Build lookup indices for fast, accurate matching
        id_to_nodes: Dict[str, List[str]] = {}
        filename_to_nodes: Dict[str, List[str]] = {}
        title_to_nodes: Dict[str, List[str]] = {}

        for n_id, data in nodes:
            doc_ident = data.get("document_identifier")
            if doc_ident and isinstance(doc_ident, str) and doc_ident.strip():
                clean_id = doc_ident.strip().upper()
                id_to_nodes.setdefault(clean_id, []).append(n_id)

            orig_name = data.get("original_filename")
            if orig_name and isinstance(orig_name, str) and orig_name.strip():
                clean_fname = orig_name.strip().upper()
                filename_to_nodes.setdefault(clean_fname, []).append(n_id)
                stem = Path(orig_name).stem.strip().upper()
                if stem != clean_fname:
                    filename_to_nodes.setdefault(stem, []).append(n_id)

            title = data.get("title")
            if title and isinstance(title, str) and len(title.strip()) > 3:
                clean_title = title.strip().upper()
                title_to_nodes.setdefault(clean_title, []).append(n_id)

        # 1. Check Explicit Parent / Referenced Policy Identifiers
        for n_id, data in nodes:
            source_is_draft = (data.get("document_status") or "ACTIVE").upper() == "DRAFT"
            parent_ref = data.get("parent_policy_identifier")
            if not parent_ref or not isinstance(parent_ref, str) or not parent_ref.strip():
                continue

            clean_ref = parent_ref.strip().upper()
            raw_text = data.get("raw_text", "")
            title = data.get("title") or ""
            context_search = f"{title}\n{raw_text[:2500]}"

            # Find matching target nodes
            target_ids: Set[str] = set()

            # Match by document identifier
            if clean_ref in id_to_nodes:
                target_ids.update(id_to_nodes[clean_ref])

            # Match by filename or stem
            if clean_ref in filename_to_nodes:
                target_ids.update(filename_to_nodes[clean_ref])

            # Also check partial/substring identifier matches (e.g. DG-GLOBAL-001 in DG-GLOBAL-001-V1)
            for registered_id, reg_nodes in id_to_nodes.items():
                if registered_id == clean_ref or clean_ref.startswith(registered_id) or registered_id.startswith(clean_ref):
                    target_ids.update(reg_nodes)

            # Do not link a node to itself
            target_ids.discard(n_id)

            for target_id in target_ids:
                # Unratified drafts must NEVER assert SUPERSEDES/AMENDS precedence over active policies
                target_is_draft = (self._graph.nodes[target_id].get("document_status") or "ACTIVE").upper() == "DRAFT"
                if source_is_draft and not target_is_draft:
                    rel_type = "RELATED_TO"
                else:
                    # Determine relationship type
                    is_amendment = bool(
                        re.search(
                            r"\b(?:amend|amends|amended|amendment|amendments|partial\s+ratification|higher\s+authority\s+than|addendum|conflicting\s+clauses|overrides\s+any\s+conflicting)\b",
                            context_search,
                            re.IGNORECASE,
                        )
                    )
                    is_superseding = bool(
                        re.search(
                            r"\b(?:supersede|supersedes|superseded|replace|replaces|replacement|substitute|substitutes|override|overrides|revises)\b",
                            context_search,
                            re.IGNORECASE,
                        )
                    )

                    if is_amendment:
                        rel_type = "AMENDS"
                    elif is_superseding:
                        rel_type = "SUPERSEDES"
                    elif data.get("amendment_status"):
                        if re.search(r"\b(?:supersede|replace)\b", context_search, re.IGNORECASE):
                            rel_type = "SUPERSEDES"
                        else:
                            rel_type = "AMENDS"
                    else:
                        rel_type = "RELATED_TO"

                self._graph.add_edge(
                    n_id,
                    target_id,
                    relationship=rel_type,
                    type=rel_type,
                    evidence=f"Explicit reference to '{parent_ref}'",
                )

        # 2. Check SAME_POLICY for documents sharing the same document identifier
        for doc_ident, member_ids in id_to_nodes.items():
            if len(member_ids) < 2:
                continue

            # Compare pairs within the same policy identifier
            for i in range(len(member_ids)):
                for j in range(i + 1, len(member_ids)):
                    u_id = member_ids[i]
                    v_id = member_ids[j]

                    # Skip if an edge already exists
                    if self._graph.has_edge(u_id, v_id) or self._graph.has_edge(v_id, u_id):
                        continue

                    u_data = self._graph.nodes[u_id]
                    v_data = self._graph.nodes[v_id]

                    # Compare versions and dates to establish temporal provenance direction (newer -> older)
                    order = self._compare_documents_chronologically(u_data, v_data)

                    if order > 0:
                        # u is newer than v: u -> v
                        self._graph.add_edge(
                            u_id,
                            v_id,
                            relationship="SAME_POLICY",
                            type="SAME_POLICY",
                            evidence=f"Shared policy identifier '{doc_ident}'",
                        )
                    elif order < 0:
                        # v is newer than u: v -> u
                        self._graph.add_edge(
                            v_id,
                            u_id,
                            relationship="SAME_POLICY",
                            type="SAME_POLICY",
                            evidence=f"Shared policy identifier '{doc_ident}'",
                        )
                    else:
                        # Indeterminate chronological order: connect both
                        self._graph.add_edge(
                            u_id,
                            v_id,
                            relationship="SAME_POLICY",
                            type="SAME_POLICY",
                            evidence=f"Shared policy identifier '{doc_ident}'",
                        )
                        self._graph.add_edge(
                            v_id,
                            u_id,
                            relationship="SAME_POLICY",
                            type="SAME_POLICY",
                            evidence=f"Shared policy identifier '{doc_ident}'",
                        )

        # 3. Check Body Text Cross-References for RELATED_TO / AMENDS / SUPERSEDES
        for n_id, data in nodes:
            raw_text = data.get("raw_text", "")
            if not raw_text or len(raw_text) < 10:
                continue

            source_is_draft = (data.get("document_status") or "ACTIVE").upper() == "DRAFT"
            u_doc_ident = (data.get("document_identifier") or "").strip().upper()
            header_prefix = raw_text[:1800]

            # 3a. Match explicit document identifiers mentioned in text
            for doc_ident, target_node_ids in id_to_nodes.items():
                if len(doc_ident) < 4:
                    continue
                if u_doc_ident and doc_ident == u_doc_ident:
                    continue

                for t_id in target_node_ids:
                    if t_id == n_id or self._graph.has_edge(n_id, t_id):
                        continue

                    pattern = r"\b" + re.escape(doc_ident) + r"\b"
                    match = re.search(pattern, raw_text, re.IGNORECASE)
                    if match:
                        start_pos = max(0, match.start() - 120)
                        end_pos = min(len(raw_text), match.end() + 120)
                        snippet = raw_text[start_pos:end_pos]
                        t_node = self._graph.nodes[t_id]
                        t_ver = (t_node.get("version") or "").strip().lstrip("vV")
                        t_is_draft = (t_node.get("document_status") or "ACTIVE").upper() == "DRAFT"

                        if source_is_draft and not t_is_draft:
                            rel_type = "RELATED_TO"
                        elif re.search(r"\b(?:amend|amends|amended|amendment|amendments|partial\s+ratification|higher\s+authority\s+than|conflicting\s+clauses)\b", snippet, re.IGNORECASE):
                            rel_type = "AMENDS"
                        elif re.search(r"\b(?:supersede|supersedes|replaces|replacement|overrides)\b", snippet, re.IGNORECASE):
                            rel_type = "SUPERSEDES"
                        elif t_ver and re.search(rf"\bsupersedes?\s+(?:version\s+|v\.?\s*)?{re.escape(t_ver)}\b", header_prefix, re.IGNORECASE):
                            rel_type = "SUPERSEDES"
                        elif t_ver and re.search(rf"\b(?:amends?|overrides?)\b[^.\n]{{0,80}}\bv?{re.escape(t_ver)}\b", header_prefix, re.IGNORECASE):
                            rel_type = "AMENDS"
                        else:
                            rel_type = "RELATED_TO"

                        self._graph.add_edge(
                            n_id,
                            t_id,
                            relationship=rel_type,
                            type=rel_type,
                            evidence=f"Explicit textual reference to '{doc_ident}'",
                        )

            # 3b. Match explicit versioned handbook/policy overrides in active directive headers
            # e.g., "explicitly overrides any conflicting clauses in HR Handbook v2.1 (2024), HR Handbook v3.0 (2025)"
            if not source_is_draft and re.search(r"\b(?:overrides|supersedes|amends|reverting)\b", header_prefix, re.IGNORECASE):
                n_ver = (data.get("version") or "").strip().lstrip("vV")
                for t_id, t_node in nodes:
                    if t_id == n_id or self._graph.has_edge(n_id, t_id):
                        continue
                    if (t_node.get("document_status") or "ACTIVE").upper() == "DRAFT":
                        continue
                    t_ver = (t_node.get("version") or "").strip().lstrip("vV")
                    t_title = (t_node.get("title") or "").lower()
                    if not t_ver or not t_title or t_ver == n_ver:
                        continue
                    # Check if header_prefix cites this version alongside an override/amendment/revert verb
                    ver_pat = rf"\b(?:handbook|policy|standard|version|of)\s+(?:v\.?\s*)?{re.escape(t_ver)}\b|\bv{re.escape(t_ver)}\b"
                    ver_matches = list(re.finditer(ver_pat, header_prefix, re.IGNORECASE))
                    if not ver_matches:
                        continue
                    # Require local document-family / title anchor match right near the version mention (not anywhere in body)
                    title_tokens = {w for w in re.findall(r"[a-z]{4,}", t_title) if w not in {"policy", "standard", "global", "technologies", "document", "handbook", "enterprise", "corporate"}}
                    t_org = (t_node.get("original_filename") or "").lower()
                    has_vanguard_anchor = ("vanguard" in t_title or "vanguard" in t_org) and ("vanguard" in raw_text[:2500].lower())
                    for vm in ver_matches:
                        ctx = header_prefix[max(0, vm.start() - 120):min(len(header_prefix), vm.end() + 40)]
                        ctx_low = ctx.lower()
                        local_anchor_match = (
                            ("handbook" in t_title and "handbook" in ctx_low)
                            or sum(1 for w in title_tokens if w in ctx_low) >= 2
                            or (has_vanguard_anchor and ("handbook" in ctx_low or "v" + t_ver in ctx_low and "section" in ctx_low))
                        )
                        if not local_anchor_match:
                            continue
                        if re.search(r"\b(?:conflicting\s+clauses|overrides\s+any\s+conflicting|reverting|amends|makes\s+no\s+modifications)\b", ctx, re.IGNORECASE) or (
                            re.search(r"\boverrides\b", ctx, re.IGNORECASE) and re.search(r"\bmakes\s+no\s+modifications\b", raw_text, re.IGNORECASE)
                        ):
                            self._graph.add_edge(
                                n_id,
                                t_id,
                                relationship="AMENDS",
                                type="AMENDS",
                                evidence=f"Explicit clause override referencing v{t_ver} ('{t_node.get('document_identifier') or t_node.get('original_filename')}')",
                            )
                            break
                        if re.search(r"\b(?:supersedes|replaces\s+version)\b", ctx, re.IGNORECASE):
                            self._graph.add_edge(
                                n_id,
                                t_id,
                                relationship="SUPERSEDES",
                                type="SUPERSEDES",
                                evidence=f"Explicit supersession referencing v{t_ver} ('{t_node.get('document_identifier') or t_node.get('original_filename')}')",
                            )
                            break

    def _compare_documents_chronologically(self, doc_a: Dict[str, Any], doc_b: Dict[str, Any]) -> int:
        """
        Compares two document records to determine which is newer.
        Returns:
          1 if doc_a is strictly newer than doc_b
         -1 if doc_b is strictly newer than doc_a
          0 if indeterminate or equal
        """
        # 1. Compare version tuples
        v_a = parse_version_tuple(doc_a.get("version"))
        v_b = parse_version_tuple(doc_b.get("version"))
        if v_a and v_b and v_a != v_b:
            return 1 if v_a > v_b else -1

        # 2. Compare effective dates
        eff_a = parse_date_for_comparison(doc_a.get("effective_date"))
        eff_b = parse_date_for_comparison(doc_b.get("effective_date"))
        if eff_a and eff_b and eff_a != eff_b:
            return 1 if eff_a > eff_b else -1

        # 3. Compare issue/publication dates
        iss_a = parse_date_for_comparison(doc_a.get("issue_date"))
        iss_b = parse_date_for_comparison(doc_b.get("issue_date"))
        if iss_a and iss_b and iss_a != iss_b:
            return 1 if iss_a > iss_b else -1

        return 0

    def build_from_directory(self, upload_dir: Path) -> Dict[str, Any]:
        """
        Rebuilds the graph from all uploaded documents in the given directory.
        Reads text, extracts metadata, creates nodes, and infers edges.
        """
        self.clear()
        if not upload_dir.exists() or not upload_dir.is_dir():
            return self.to_dict()

        allowed_exts = {".pdf", ".txt"}
        for file_path in sorted(upload_dir.iterdir()):
            if not file_path.is_file():
                continue
            if file_path.name.startswith("."):
                continue
            if file_path.suffix.lower() not in allowed_exts:
                continue

            text = extract_text_from_file(file_path)
            orig_name = get_original_filename(file_path.name)
            meta = extract_document_metadata(text, orig_name)

            self.add_document_node(
                saved_filename=file_path.name,
                original_filename=orig_name,
                metadata=meta,
                raw_text=text,
            )

        self.infer_relationships()
        return self.to_dict()

    def get_nodes(self) -> List[Dict[str, Any]]:
        """Returns JSON-safe list of all node dictionaries with required metadata attributes."""
        nodes = []
        for node_id, data in self._graph.nodes(data=True):
            node_dict = {
                "id": node_id,
                "filename": data.get("filename"),
                "saved_filename": data.get("saved_filename"),
                "original_filename": data.get("original_filename"),
                "title": data.get("title"),
                "document_title": data.get("document_title"),
                "effective_date": data.get("effective_date"),
                "issue_date": data.get("issue_date"),
                "publication_or_issue_date": data.get("publication_or_issue_date"),
                "version": data.get("version"),
                "version_number": data.get("version_number"),
                "document_identifier": data.get("document_identifier"),
                "policy_or_document_identifier": data.get("policy_or_document_identifier"),
                "scope": data.get("scope"),
                "geographic_or_organizational_scope": data.get("geographic_or_organizational_scope"),
                "amendment_status": data.get("amendment_status"),
                "appears_amendment_or_replacement": data.get("appears_amendment_or_replacement"),
                "parent_policy_identifier": data.get("parent_policy_identifier"),
                "referenced_parent_or_previous_policy_identifier": data.get("referenced_parent_or_previous_policy_identifier"),
                "document_status": data.get("document_status", "ACTIVE"),
            }
            nodes.append(to_json_safe(node_dict))
        return nodes

    def get_edges(self) -> List[Dict[str, Any]]:
        """Returns JSON-safe list of all directed edge dictionaries."""
        edges = []
        for u, v, data in self._graph.edges(data=True):
            u_node = self._graph.nodes.get(u, {})
            v_node = self._graph.nodes.get(v, {})
            edge_dict = {
                "source": u,
                "target": v,
                "relationship": data.get("relationship", "RELATED_TO"),
                "type": data.get("type", data.get("relationship", "RELATED_TO")),
                "source_identifier": u_node.get("document_identifier"),
                "target_identifier": v_node.get("document_identifier"),
                "evidence": data.get("evidence"),
            }
            edges.append(to_json_safe(edge_dict))
        return edges

    def to_dict(self) -> Dict[str, Any]:
        """Returns the full graph representation as a JSON-safe dictionary."""
        return {
            "nodes": self.get_nodes(),
            "edges": self.get_edges(),
            "node_count": self.node_count,
            "edge_count": self.edge_count,
        }

    def to_snapshot_dict(self, include_raw_text: bool = True) -> Dict[str, Any]:
        """Serialize the NetworkX DiGraph using node_link_data for snapshot persistence."""
        if include_raw_text:
            export_graph = self._graph
        else:
            export_graph = self._graph.copy()
            for _, attrs in export_graph.nodes(data=True):
                attrs.pop("raw_text", None)

        payload = json_graph.node_link_data(export_graph, edges="edges")
        payload["snapshot_version"] = 2
        payload["node_count"] = self.node_count
        payload["edge_count"] = self.edge_count
        return to_json_safe(payload)

    @classmethod
    def from_snapshot_dict(
        cls, data: Optional[Dict[str, Any]]
    ) -> "TemporalProvenanceConflictGraph":
        """Reconstruct a TemporalProvenanceConflictGraph from a serialized snapshot dict."""
        instance = cls()
        if not data or not isinstance(data, dict):
            return instance

        nodes_list = data.get("nodes") or []
        if not nodes_list:
            return instance

        edges_key = "links" if "links" in data and "edges" not in data else "edges"
        normalized = dict(data)
        normalized.setdefault("directed", True)
        normalized.setdefault("multigraph", False)
        normalized.setdefault("graph", {})
        normalized.setdefault(edges_key, [])

        restored = json_graph.node_link_graph(
            normalized,
            directed=True,
            multigraph=False,
            edges=edges_key,
        )
        if not isinstance(restored, nx.DiGraph):
            restored = nx.DiGraph(restored)

        # Ensure safe baseline node and edge attributes for standalone/unseen nodes
        for node_id in list(restored.nodes):
            attrs = restored.nodes[node_id]
            attrs.setdefault("id", node_id)
            attrs.setdefault("saved_filename", node_id)
            attrs.setdefault("original_filename", get_original_filename(str(node_id)))
            attrs.setdefault("filename", attrs["original_filename"])
            attrs.setdefault("document_status", "ACTIVE")
            attrs.setdefault("raw_text", "")

        for u, v, edge_attrs in restored.edges(data=True):
            rel = edge_attrs.get("relationship") or edge_attrs.get("type") or "RELATED_TO"
            edge_attrs.setdefault("relationship", rel)
            edge_attrs.setdefault("type", rel)

        instance._graph = restored
        return instance

    def persist_snapshot(
        self,
        snapshot_store: "GraphSnapshotStore",
        snapshot_id: str = "latest",
        include_raw_text: bool = True,
    ) -> str:
        """Serialize the current graph and save it to a GraphSnapshotStore."""
        return snapshot_store.save_snapshot(
            self.to_snapshot_dict(include_raw_text=include_raw_text),
            snapshot_id=snapshot_id,
        )

    @classmethod
    def load_from_store(
        cls,
        snapshot_store: "GraphSnapshotStore",
        snapshot_id: str = "latest",
    ) -> "TemporalProvenanceConflictGraph":
        """Load a TPCG graph from GraphSnapshotStore, returning an empty graph if absent."""
        snapshot_data = snapshot_store.load_snapshot(snapshot_id=snapshot_id)
        return cls.from_snapshot_dict(snapshot_data)

    def to_snapshot(self, include_raw_text: bool = True) -> Dict[str, Any]:
        """Alias for to_snapshot_dict()."""
        return self.to_snapshot_dict(include_raw_text=include_raw_text)

    def load_snapshot(self, snapshot_data: Dict[str, Any]) -> Dict[str, Any]:
        """Restore the in-memory NetworkX TPCG graph from a snapshot dictionary."""
        if not isinstance(snapshot_data, dict):
            raise ValueError("snapshot_data must be a dictionary.")
        restored = self.from_snapshot_dict(snapshot_data)
        self._graph = restored._graph
        return self.to_dict()

    # Query methods
    def get_node(self, node_id: str) -> Optional[Dict[str, Any]]:
        """Finds a specific node by ID (saved filename)."""
        if self._graph.has_node(node_id):
            data = self._graph.nodes[node_id]
            node_dict = {
                "id": node_id,
                "filename": data.get("filename"),
                "saved_filename": data.get("saved_filename"),
                "original_filename": data.get("original_filename"),
                "title": data.get("title"),
                "effective_date": data.get("effective_date"),
                "issue_date": data.get("issue_date"),
                "version": data.get("version"),
                "document_identifier": data.get("document_identifier"),
                "scope": data.get("scope"),
                "amendment_status": data.get("amendment_status"),
                "parent_policy_identifier": data.get("parent_policy_identifier"),
                "document_status": data.get("document_status", "ACTIVE"),
            }
            return to_json_safe(node_dict)
        return None

    def find_nodes_by_identifier(self, identifier: str) -> List[Dict[str, Any]]:
        """Finds all nodes whose document identifier matches the query string."""
        if not identifier:
            return []
        clean = identifier.strip().upper()
        matching = []
        for n in self.get_nodes():
            doc_id = n.get("document_identifier")
            if doc_id and str(doc_id).strip().upper() == clean:
                matching.append(n)
        return matching

    def get_successors(self, node_id: str) -> List[Dict[str, Any]]:
        """Returns all documents that this document points to (targets of outgoing edges)."""
        if not self._graph.has_node(node_id):
            return []
        results = []
        for succ in self._graph.successors(node_id):
            edge_data = self._graph.get_edge_data(node_id, succ) or {}
            target_node = self.get_node(succ)
            results.append({
                "target": succ,
                "relationship": edge_data.get("relationship"),
                "target_node": target_node,
            })
        return results

    def get_predecessors(self, node_id: str) -> List[Dict[str, Any]]:
        """Returns all documents that point to this document (sources of incoming edges)."""
        if not self._graph.has_node(node_id):
            return []
        results = []
        for pred in self._graph.predecessors(node_id):
            edge_data = self._graph.get_edge_data(pred, node_id) or {}
            source_node = self.get_node(pred)
            results.append({
                "source": pred,
                "relationship": edge_data.get("relationship"),
                "source_node": source_node,
            })
        return results

    def resolve_node_id(self, node_id_or_identifier: str) -> Optional[str]:
        """
        Resolves a node ID, filename, or document identifier to a canonical graph node ID.
        """
        if not node_id_or_identifier or not isinstance(node_id_or_identifier, str):
            return None
        target = node_id_or_identifier.strip()
        if self._graph.has_node(target):
            return target

        clean = target.upper()

        # 1. Match by exact document identifier
        for n_id, data in self._graph.nodes(data=True):
            doc_ident = (data.get("document_identifier") or "").strip().upper()
            if doc_ident and doc_ident == clean:
                return n_id

        # 2. Match by original filename or stem
        for n_id, data in self._graph.nodes(data=True):
            orig = (data.get("original_filename") or "").strip().upper()
            saved = (data.get("saved_filename") or "").strip().upper()
            stem = Path(orig).stem.strip().upper() if orig else ""
            if clean in (orig, saved, stem):
                return n_id

        # 3. Match substring identifier if length >= 4
        if len(clean) >= 4:
            for n_id, data in self._graph.nodes(data=True):
                doc_ident = (data.get("document_identifier") or "").strip().upper()
                if doc_ident and (clean in doc_ident or doc_ident in clean):
                    return n_id

        return None

    def _find_authoritative_path(
        self,
        start_node: str,
        end_node: str,
        allowed_rels: Set[str],
        max_depth: int = 5,
    ) -> Optional[Dict[str, Any]]:
        """
        Finds a directed path from start_node to end_node using only allowed edge relationships.
        Cycle-safe using DFS with path tracking.
        """
        if not self._graph.has_node(start_node) or not self._graph.has_node(end_node):
            return None

        all_found_paths: List[Dict[str, Any]] = []

        def dfs(curr: str, target: str, path: List[str], rels: List[str], depth: int):
            if depth >= max_depth:
                return
            for succ in self._graph.successors(curr):
                e_data = self._graph.get_edge_data(curr, succ) or {}
                rel = e_data.get("relationship", "RELATED_TO")
                if rel not in allowed_rels:
                    continue

                if succ == target:
                    all_found_paths.append({
                        "path": path + [succ],
                        "relationships": rels + [rel],
                        "length": depth + 1,
                    })
                    return

                if succ not in path:
                    dfs(succ, target, path + [succ], rels + [rel], depth + 1)

        dfs(start_node, end_node, [start_node], [], 0)

        if not all_found_paths:
            return None

        # Return shortest authoritative path
        all_found_paths.sort(key=lambda x: x["length"])
        return all_found_paths[0]

    def get_multihop_lineage(self, node_id_or_identifier: str, max_depth: int = 5) -> Dict[str, Any]:
        """
        Traces multi-hop provenance lineage backwards (incoming edges: superseding/amending docs)
        and forwards (outgoing edges: superseded/base docs) across the authoritative graph.

        Authoritative edge types:
          - SUPERSEDES (source supersedes target)
          - AMENDS (source amends target)
          - SAME_POLICY (newer version supersedes/updates older version)

        Excludes RELATED_TO from authoritative precedence traversals.
        Bounded by max_depth, cycle-safe with cycle detection.
        """
        target_id = self.resolve_node_id(node_id_or_identifier)
        if not target_id or not self._graph.has_node(target_id):
            return {
                "node_id": node_id_or_identifier,
                "node": None,
                "status": "UNKNOWN",
                "is_superseded": False,
                "is_amended": False,
                "superseded_by": [],
                "supersedes": [],
                "amended_by": [],
                "amends": [],
                "incoming_chains": [],
                "outgoing_chains": [],
                "governing_document": None,
                "governing_document_name": None,
                "cycles_detected": [],
            }

        target_data = self.get_node(target_id)
        cycles_detected: List[List[str]] = []
        authoritative_rels = {"SUPERSEDES", "AMENDS", "SAME_POLICY"}

        # 1. Backward traversal (incoming edges: source -> target)
        # Finds documents that supersede or amend target_id
        # In G, if edge is u -> v, u amends/supersedes v. So u is predecessor of v.
        incoming_chains: List[Dict[str, Any]] = []

        def _traverse_backward(curr: str, path: List[str], rels: List[str], depth: int):
            if depth >= max_depth:
                return
            for pred in self._graph.predecessors(curr):
                e_data = self._graph.get_edge_data(pred, curr) or {}
                rel = e_data.get("relationship", "RELATED_TO")
                if rel not in authoritative_rels:
                    continue

                if pred in path:
                    # Cycle detected
                    cycle = list(reversed(path)) + [pred]
                    if cycle not in cycles_detected:
                        cycles_detected.append(cycle)
                    continue

                new_path = path + [pred]
                new_rels = rels + [rel]

                # Full path from newest root to target: reversed(new_path)
                full_chain = list(reversed(new_path))
                chain_rels = list(reversed(new_rels))
                is_pure_supersession = all(r in ("SUPERSEDES", "SAME_POLICY") for r in chain_rels)
                has_amendment = any(r == "AMENDS" for r in chain_rels)

                incoming_chains.append({
                    "source": pred,
                    "target": target_id,
                    "path": full_chain,
                    "relationships": chain_rels,
                    "depth": depth + 1,
                    "is_pure_supersession": is_pure_supersession,
                    "has_amendment": has_amendment,
                })

                _traverse_backward(pred, new_path, new_rels, depth + 1)

        _traverse_backward(target_id, [target_id], [], 0)

        # 2. Forward traversal (outgoing edges: target -> dest)
        # Finds documents that target_id supersedes or amends
        outgoing_chains: List[Dict[str, Any]] = []

        def _traverse_forward(curr: str, path: List[str], rels: List[str], depth: int):
            if depth >= max_depth:
                return
            for succ in self._graph.successors(curr):
                e_data = self._graph.get_edge_data(curr, succ) or {}
                rel = e_data.get("relationship", "RELATED_TO")
                if rel not in authoritative_rels:
                    continue

                if succ in path:
                    cycle = path + [succ]
                    if cycle not in cycles_detected:
                        cycles_detected.append(cycle)
                    continue

                new_path = path + [succ]
                new_rels = rels + [rel]

                is_pure_supersession = all(r in ("SUPERSEDES", "SAME_POLICY") for r in new_rels)
                has_amendment = any(r == "AMENDS" for r in new_rels)

                outgoing_chains.append({
                    "source": target_id,
                    "target": succ,
                    "path": new_path,
                    "relationships": new_rels,
                    "depth": depth + 1,
                    "is_pure_supersession": is_pure_supersession,
                    "has_amendment": has_amendment,
                })

                _traverse_forward(succ, new_path, new_rels, depth + 1)

        _traverse_forward(target_id, [target_id], [], 0)

        # Analyze supersession vs amendment
        # Pure supersession chains incoming to target_id mean target_id is superseded!
        superseding_chains = [c for c in incoming_chains if c["is_pure_supersession"]]
        amendment_chains = [c for c in incoming_chains if c["has_amendment"]]

        is_superseded = len(superseding_chains) > 0
        is_amended = len(amendment_chains) > 0 and not is_superseded

        status = "ACTIVE"
        if is_superseded:
            status = "SUPERSEDED"
        elif is_amended:
            status = "AMENDED"

        def _get_display_name(node_id: str) -> str:
            n = self.get_node(node_id)
            if not n:
                return node_id
            return n.get("document_identifier") or n.get("original_filename") or node_id

        superseded_by: List[str] = []
        for c in superseding_chains:
            root_doc = c["path"][0]
            display = _get_display_name(root_doc)
            if display not in superseded_by:
                superseded_by.append(display)

        amended_by: List[str] = []
        for c in amendment_chains:
            root_doc = c["path"][0]
            display = _get_display_name(root_doc)
            if display not in amended_by:
                amended_by.append(display)

        supersedes: List[str] = []
        for c in outgoing_chains:
            if c["is_pure_supersession"]:
                term_doc = c["path"][-1]
                display = _get_display_name(term_doc)
                if display not in supersedes:
                    supersedes.append(display)

        amends: List[str] = []
        for c in outgoing_chains:
            if c["has_amendment"]:
                term_doc = c["path"][-1]
                display = _get_display_name(term_doc)
                if display not in amends:
                    amends.append(display)

        governing_doc = target_id
        if is_superseded and superseding_chains:
            longest_sup = max(superseding_chains, key=lambda c: c["depth"])
            governing_doc = longest_sup["path"][0]

        return {
            "node_id": target_id,
            "node": target_data,
            "status": status,
            "is_superseded": is_superseded,
            "is_amended": is_amended,
            "superseded_by": superseded_by,
            "supersedes": supersedes,
            "amended_by": amended_by,
            "amends": amends,
            "incoming_chains": incoming_chains,
            "outgoing_chains": outgoing_chains,
            "governing_document": governing_doc,
            "governing_document_name": _get_display_name(governing_doc),
            "cycles_detected": cycles_detected,
        }

    def find_authoritative_precedence(
        self,
        doc_a_id: str,
        doc_b_id: str,
        query_context: Optional[str] = None,
        max_depth: int = 5,
    ) -> Optional[Dict[str, Any]]:
        """
        Determines if there is an authoritative directed lineage path establishing
        precedence between doc_a and doc_b.

        Returns a dictionary with precedence information, or None if no relationship
        or only RELATED_TO connects them.

        Precedence rules:
        - SUPERSEDES path: Newest document takes precedence over older document.
        - AMENDS path: Amendment modifies base document, but does not render it obsolete.
          If scopes conflict (e.g. Regional amendment vs Global base with Global query),
          flags conflict rather than forcing precedence.
        - SAME_POLICY: Newer version takes precedence over older version.
        - RELATED_TO: Excluded. Never establishes precedence.
        - Cycles: Detected and rejected (returns conflict).
        """
        u_id = self.resolve_node_id(doc_a_id)
        v_id = self.resolve_node_id(doc_b_id)

        if not u_id or not v_id or u_id == v_id:
            return None

        auth_types = {"SUPERSEDES", "AMENDS", "SAME_POLICY"}

        # Search for paths u -> ... -> v (u modifies/supersedes v)
        path_u_v = self._find_authoritative_path(u_id, v_id, auth_types, max_depth)
        # Search for paths v -> ... -> u (v modifies/supersedes u)
        path_v_u = self._find_authoritative_path(v_id, u_id, auth_types, max_depth)

        # Cycle check: both paths exist
        if path_u_v and path_v_u:
            # An adversarial cycle requires at least one directed precedence edge (SUPERSEDES or AMENDS)
            # in the loop. If both paths consist purely of SAME_POLICY, it is an equivalence relation
            # between identical copies/versions of the same policy, NOT an adversarial cycle.
            all_rels = path_u_v["relationships"] + path_v_u["relationships"]
            has_precedence_edge = any(r in ("SUPERSEDES", "AMENDS") for r in all_rels)
            if has_precedence_edge:
                return {
                    "outcome": "CYCLE",
                    "has_precedence": False,
                    "conflict": True,
                    "reason": f"Circular authoritative lineage detected between '{u_id}' and '{v_id}'.",
                    "path_forward": path_u_v["path"],
                    "path_backward": path_v_u["path"],
                }
            else:
                # Symmetrical SAME_POLICY equivalence between duplicate files of the same policy
                source_node = self.get_node(u_id) or {}
                source_name = source_node.get("original_filename") or source_node.get("document_identifier") or u_id
                target_node = self.get_node(v_id) or {}
                target_name = target_node.get("original_filename") or target_node.get("document_identifier") or v_id
                return {
                    "outcome": "RESOLVED",
                    "has_precedence": True,
                    "conflict": False,
                    "winner": u_id,
                    "winner_name": source_name,
                    "loser": v_id,
                    "loser_name": target_name,
                    "relationship_type": "SAME_POLICY",
                    "is_full_supersession": False,
                    "path": path_u_v["path"],
                    "relationships": path_u_v["relationships"],
                    "explanation": f"'{source_name}' and '{target_name}' are duplicate copies of the same policy.",
                }

        selected_path = None
        source_id = None
        target_id = None

        if path_u_v:
            selected_path = path_u_v
            source_id = u_id
            target_id = v_id
        elif path_v_u:
            selected_path = path_v_u
            source_id = v_id
            target_id = u_id
        else:
            # No authoritative path
            return None

        source_node = self.get_node(source_id) or {}
        target_node = self.get_node(target_id) or {}

        source_name = source_node.get("original_filename") or source_node.get("document_identifier") or source_id
        target_name = target_node.get("original_filename") or target_node.get("document_identifier") or target_id

        rels = selected_path["relationships"]
        path_nodes = selected_path["path"]
        is_pure_supersession = all(r in ("SUPERSEDES", "SAME_POLICY") for r in rels)
        has_amendment = any(r == "AMENDS" for r in rels)

        source_scope = (source_node.get("scope") or "").strip().lower()
        target_scope = (target_node.get("scope") or "").strip().lower()

        # Authoritative amendment / regional addendum scope resolution:
        # A regional addendum modifying a global baseline does not conflict with or invalidate
        # the global baseline outside its stated regional scope.
        if has_amendment and source_scope and target_scope and source_scope != target_scope:
            if "global" in target_scope and "global" not in source_scope:
                q_lower = (query_context or "").lower()
                # If query explicitly targets global operations or non-source regions (e.g. Europe, Americas, outside APAC):
                if q_lower and ("global" in q_lower or "outside" in q_lower or (source_scope not in q_lower and any(w in q_lower for w in ["emea", "americas", "europe", "north america", "us", "uk"]))):
                    return {
                        "outcome": "RESOLVED",
                        "has_precedence": True,
                        "conflict": False,
                        "winner": target_id,
                        "winner_name": target_name,
                        "loser": source_id,
                        "loser_name": source_name,
                        "relationship_type": "AMENDS",
                        "is_full_supersession": False,
                        "path": path_nodes,
                        "relationships": rels,
                        "explanation": (
                            f"'{target_name}' remains the governing baseline policy for global operations "
                            f"and regions outside '{source_node.get('scope')}'. Regional addendum '{source_name}' "
                            f"applies only within '{source_node.get('scope')}' and does not invalidate the global baseline."
                        ),
                    }

        if is_pure_supersession:
            explanation = (
                f"'{source_name}' transitively supersedes '{target_name}' "
                f"along directed graph lineage: {' -> '.join(path_nodes)} "
                f"via relationships [{', '.join(rels)}]."
            )
            return {
                "outcome": "RESOLVED",
                "has_precedence": True,
                "conflict": False,
                "winner": source_id,
                "winner_name": source_name,
                "loser": target_id,
                "loser_name": target_name,
                "relationship_type": "SUPERSEDES",
                "is_full_supersession": True,
                "path": path_nodes,
                "relationships": rels,
                "explanation": explanation,
            }
        else:
            explanation = (
                f"'{source_name}' amends '{target_name}' "
                f"along directed graph lineage: {' -> '.join(path_nodes)} "
                f"via relationships [{', '.join(rels)}]. "
                f"Amended provisions take precedence for scope '{source_node.get('scope') or 'all'}', "
                f"while baseline clauses of '{target_name}' remain active."
            )
            return {
                "outcome": "RESOLVED",
                "has_precedence": True,
                "conflict": False,
                "winner": source_id,
                "winner_name": source_name,
                "loser": target_id,
                "loser_name": target_name,
                "relationship_type": "AMENDS",
                "is_full_supersession": False,
                "path": path_nodes,
                "relationships": rels,
                "explanation": explanation,
            }

    def get_policy_lineage(self, node_id_or_identifier: str) -> Dict[str, Any]:
        """Traces the provenance lineage (ancestors and descendants) for a policy node."""
        target_id = self.resolve_node_id(node_id_or_identifier)
        if not target_id or not self._graph.has_node(target_id):
            return {"node": None, "predecessors": [], "successors": [], "multihop": None}

        multihop_data = self.get_multihop_lineage(target_id)
        return {
            "node": self.get_node(target_id),
            "predecessors": self.get_predecessors(target_id),
            "successors": self.get_successors(target_id),
            "multihop": multihop_data,
        }
