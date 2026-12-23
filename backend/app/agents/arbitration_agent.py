"""
Resolution & Arbitration Agent for TruthGuard-Chronos.

Uses LangGraph to arbitrate between conflicting evidence and produce a final,
defensible resolution to a user question.

Arbitration logic (purely deterministic — no LLM calls):
  1. If the Critic gives PASS → accept the draft, outcome = RESOLVED.
  2. If the Critic flags ONLY citation/coverage issues (no conflict) → repair and RESOLVED.
  3. If explicit SUPERSEDES / AMENDS provenance exists for the conflict → apply it, RESOLVED.
  4. If conflicting rules exist but no explicit provenance resolves them → CONFLICT.
  5. If evidence is absent or ABSTAIN from critic → ABSTAIN.

Outcomes:
  RESOLVED  — a defensible final answer exists and is returned.
  CONFLICT  — unresolved contradictions remain; conflicting evidence is surfaced.
  ABSTAIN   — insufficient evidence to produce any answer.
"""

import re
from pathlib import Path
from typing import TypedDict, List, Dict, Any, Optional

from langgraph.graph import StateGraph, START, END

try:
    from app.agents.retriever_chrono_annotator import RetrieverChronoAnnotatorAgent
    from app.agents.synthesizer import SynthesizerAgent
    from app.agents.critic_agent import CriticAgent
    from app.agents.citation_validator import audit_citations_and_claims
    from app.graph.tpcg import TemporalProvenanceConflictGraph, to_json_safe
    from app.graph.conflict_detector import ConflictDetector
    from app.storage.factory import build_storage_bundle
    from app.storage.interfaces import AuditRecord, MetadataAuditStore
except ImportError:
    from retriever_agent import RetrieverChronoAnnotatorAgent
    from synthesizer_agent import SynthesizerAgent
    from critic_agent import CriticAgent
    from citation_validator import audit_citations_and_claims
    from tpcg import TemporalProvenanceConflictGraph, to_json_safe
    from conflict_detector import ConflictDetector
    from app.storage.factory import build_storage_bundle
    from app.storage.interfaces import AuditRecord, MetadataAuditStore


# ─────────────────────────────────────────────────────────────────────────────
# State
# ─────────────────────────────────────────────────────────────────────────────

class ArbitrationState(TypedDict, total=False):
    # Inputs
    question: str
    top_k: int
    filter_files: Optional[List[str]]

    # Retrieval
    retrieved_passages: List[Dict[str, Any]]
    temporal_provenance_metadata: Dict[str, Any]

    # Synthesis
    draft_answer: str
    citations: List[Dict[str, Any]]
    is_sufficiently_supported: bool

    # Critic
    critic_status: str
    critic_issues: List[Dict[str, Any]]
    critic_recommended_action: str

    # Arbitration decision
    outcome: str                    # RESOLVED | CONFLICT | ABSTAIN
    final_answer: str
    explanation: str
    conflicting_evidence: List[Dict[str, Any]]
    abstention_reason: str
    resolution_basis: str           # what rule/provenance resolved the conflict


# ─────────────────────────────────────────────────────────────────────────────
# ArbitrationAgent
# ─────────────────────────────────────────────────────────────────────────────

class ArbitrationAgent:
    """
    LangGraph-based Resolution & Arbitration Agent.

    Integrates Retriever → Synthesizer → Critic → Arbitrator into a 4-node pipeline.
    Never silently resolves conflicts by assuming newest = correct.
    """

    def __init__(
        self,
        tpcg: Optional[TemporalProvenanceConflictGraph] = None,
        upload_dir: Optional[Path] = None,
        metadata_audit: Optional[MetadataAuditStore] = None,
    ):
        self.upload_dir = upload_dir or (Path(__file__).resolve().parent.parent.parent / "uploads")
        if tpcg is None:
            self.tpcg = TemporalProvenanceConflictGraph()
            self.tpcg.build_from_directory(self.upload_dir)
        else:
            self.tpcg = tpcg
        if metadata_audit is not None:
            self.metadata_audit: Optional[MetadataAuditStore] = metadata_audit
        else:
            try:
                self.metadata_audit = build_storage_bundle().metadata_audit
            except Exception:
                self.metadata_audit = None
        self.retriever = RetrieverChronoAnnotatorAgent(tpcg=self.tpcg, upload_dir=self.upload_dir)
        self.synthesizer = SynthesizerAgent(tpcg=self.tpcg, upload_dir=self.upload_dir)
        self.critic = CriticAgent(tpcg=self.tpcg, upload_dir=self.upload_dir)
        self.workflow = self._build_workflow()
        self.app = self.workflow.compile()

    def _build_workflow(self) -> StateGraph:
        wf = StateGraph(ArbitrationState)
        wf.add_node("synthesize", self._synthesize_node)
        wf.add_node("critique", self._critique_node)
        wf.add_node("arbitrate", self._arbitrate_node)
        wf.add_edge(START, "synthesize")
        wf.add_edge("synthesize", "critique")
        wf.add_edge("critique", "arbitrate")
        wf.add_edge("arbitrate", END)
        return wf

    # ── Node 1: synthesize ────────────────────────────────────────────────────

    def _synthesize_node(self, state: ArbitrationState) -> Dict[str, Any]:
        question = state.get("question", "")
        top_k = state.get("top_k", 5)
        filter_files = state.get("filter_files")

        result = self.synthesizer.run(
            question=question,
            top_k=top_k,
            filter_files=filter_files,
        )
        return {
            "draft_answer": result.get("draft_answer", ""),
            "citations": result.get("citations", []),
            "retrieved_passages": result.get("retrieved_evidence", []),
            "temporal_provenance_metadata": result.get("temporal_provenance_metadata", {}),
            "is_sufficiently_supported": result.get("is_sufficiently_supported", False),
        }

    # ── Node 2: critique ──────────────────────────────────────────────────────

    def _critique_node(self, state: ArbitrationState) -> Dict[str, Any]:
        question = state.get("question", "")
        draft = state.get("draft_answer", "")
        top_k = state.get("top_k", 5)
        filter_files = state.get("filter_files")

        result = self.critic.run(
            question=question,
            draft_answer=draft,
            top_k=max(top_k, 10),
            filter_files=filter_files,
            citations=state.get("citations", []),
            passages=state.get("retrieved_passages", []),
        )
        return {
            "critic_status": result.get("critic_status", "ABSTAIN"),
            "critic_issues": result.get("issues", []),
            "critic_recommended_action": result.get("recommended_action", ""),
        }

    # ── Node 3: arbitrate ─────────────────────────────────────────────────────

    def _arbitrate_node(self, state: ArbitrationState) -> Dict[str, Any]:
        critic_status = state.get("critic_status", "ABSTAIN")
        critic_issues = state.get("critic_issues", [])
        draft_answer = state.get("draft_answer", "")
        citations = state.get("citations", [])
        passages = state.get("retrieved_passages", [])
        is_supported = state.get("is_sufficiently_supported", False)

        # Check claim grounding & citation precision
        citation_audit = audit_citations_and_claims(
            draft_answer=draft_answer,
            passages=passages,
            citations=citations,
            question=state.get("question"),
        )
        pruning_note = ""
        pruning_basis = ""
        if citation_audit.has_pruned_claims:
            if not citation_audit.pruned_draft_answer:
                # All drafted claims failed citation validation or grounding
                return {
                    "outcome": "ABSTAIN",
                    "final_answer": "",
                    "explanation": (
                        "The draft answer contained factual assertions that could not be grounded in "
                        "the retrieved documents. To prevent hallucination, the system abstains from answering."
                    ),
                    "conflicting_evidence": [],
                    "abstention_reason": (
                        "All drafted claims failed citation validation or lacked grounding in retrieved evidence."
                    ),
                    "resolution_basis": "Failed claim-level citation validation across all drafted assertions.",
                }
            else:
                draft_answer = citation_audit.pruned_draft_answer
                pruning_note = (
                    "\n\nGrounding Note: Certain unverified or improperly cited claims were omitted "
                    "because their citations could not be substantiated against retrieved source passages."
                )
                pruning_basis = (
                    f"Retained {len(citation_audit.supported_claims)} verified claim(s); pruned "
                    f"{len(citation_audit.unsupported_claims) + len(citation_audit.invalid_index_claims) + len(citation_audit.uncited_factual_claims)} ungrounded or invalidly cited claim(s)."
                )

        # Classify critic issues by type
        high_issues = [
            i for i in critic_issues
            if i.get("severity") == "HIGH" and i.get("issue_type") not in (
                "missing_or_incorrect_citation", "unsupported_cited_claim",
                "unsupported_claim", "unsupported_inquiry_attribute"
            )
        ]
        conflict_issues = [i for i in critic_issues if i.get("issue_type") in (
            "conflicting_rules", "global_vs_regional_scope_mismatch",
        )]
        outdated_issues = [i for i in critic_issues if i.get("issue_type") == "outdated_policy_statement"]
        supersession_issues = [i for i in critic_issues if i.get("issue_type") == "incorrect_supersession_assumption"]
        citation_only_issues = [i for i in critic_issues if i.get("issue_type") in (
            "missing_or_incorrect_citation", "low_evidence_coverage", "unsupported_cited_claim", "unsupported_claim"
        )]
        has_unsupported_attr = any(
            i.get("issue_type") in ("unsupported_inquiry_attribute", "answer_does_not_address_query")
            for i in critic_issues
        )

        # ── Case 1: ABSTAIN — no evidence at all, unsupported attribute, or off-topic answer ──
        if critic_status == "ABSTAIN" or has_unsupported_attr or not is_supported or not passages:
            return {
                "outcome": "ABSTAIN",
                "final_answer": "",
                "explanation": (
                    "Insufficient evidence was retrieved from the uploaded documents "
                    "to answer this question reliably. No answer is provided."
                ),
                "conflicting_evidence": [],
                "abstention_reason": (
                    state.get("critic_recommended_action") or
                    "No relevant passages found for the question."
                ),
                "resolution_basis": "",
            }

        # ── Case 2: PASS — no significant issues ─────────────────────────────
        if critic_status == "PASS":
            return {
                "outcome": "RESOLVED",
                "final_answer": draft_answer,
                "explanation": (
                    "The draft answer passed all critic checks. "
                    "It is grounded in the retrieved evidence with no unresolved conflicts."
                ),
                "conflicting_evidence": [],
                "abstention_reason": "",
                "resolution_basis": "Critic returned PASS — no adversarial issues identified.",
            }

        # ── Case 3: FLAG but only minor citation / coverage issues ────────────
        if critic_issues and not high_issues and not conflict_issues and not supersession_issues:
            note = ""
            if citation_only_issues:
                note = (
                    "\n\nNote: The critic identified minor citation or coverage issues. "
                    "Key claims should be independently verified against source documents."
                )
            if outdated_issues:
                note += (
                    "\n\nNote: One or more cited passages may be from a superseded document. "
                    "Verify against the most current version before acting."
                )
            final_note = note + (pruning_note if pruning_note not in draft_answer else "")
            return {
                "outcome": "RESOLVED",
                "final_answer": draft_answer + final_note,
                "explanation": (
                    "The draft answer was accepted with minor qualifications. "
                    "No structural conflicts or unsupported claims were identified."
                ),
                "conflicting_evidence": [],
                "abstention_reason": "",
                "resolution_basis": (pruning_basis + " " if pruning_basis else "") + "Critic raised only minor issues; no conflicts blocked resolution.",
            }

        # ── Case 4: Explicit SUPERSEDES / AMENDS provenance exists ───────────
        superseded_filenames: Dict[str, List[str]] = {}
        superseding_filenames: Dict[str, List[str]] = {}
        multihop_traces: List[str] = []
        has_unresolved_cycle = False
        has_unresolved_scope = False
        cycle_reasons: List[str] = []
        scope_reasons: List[str] = []

        for p in passages:
            prov = p.get("provenance", {})
            fname = p.get("metadata", {}).get("filename") or p.get("original_filename", "")
            if prov.get("supersedes"):
                superseding_filenames[fname] = list(prov["supersedes"])
            if prov.get("is_superseded_warning") and prov.get("superseded_by"):
                superseded_filenames[fname] = list(prov["superseded_by"])

        # Also check direct and multi-hop TPCG graph lineage
        if self.tpcg and self.tpcg.graph:
            distinct_doc_ids = list({
                p.get("saved_filename") or p.get("metadata", {}).get("saved_filename") or p.get("original_filename")
                for p in passages
                if (p.get("saved_filename") or p.get("metadata", {}).get("saved_filename") or p.get("original_filename"))
            })

            q_lower = str(state.get("question", "")).lower()
            draft_lower = str(draft_answer).lower()
            cited_docs = {
                str(c.get("document") or c.get("filename") or c.get("saved_filename") or "").lower()
                for c in state.get("citations", [])
            }

            def _doc_is_relevant(doc_name: str) -> bool:
                if not doc_name:
                    return False
                d_str = str(doc_name).lower()
                base_name = Path(d_str).name
                stem = Path(d_str).stem
                raw_name = base_name.split("_", 1)[-1] if "_" in base_name else base_name
                raw_stem = stem.split("_", 1)[-1] if "_" in stem else stem
                return (
                    d_str in draft_lower or d_str in q_lower or d_str in cited_docs
                    or base_name in draft_lower or base_name in q_lower or base_name in cited_docs
                    or (len(raw_name) >= 4 and (raw_name in draft_lower or raw_name in q_lower or raw_name in cited_docs))
                    or (len(raw_stem) >= 4 and (raw_stem in draft_lower or raw_stem in q_lower or raw_stem in cited_docs))
                )

            # 1. Direct 1-hop follow-up edges (SUPERSEDES, AMENDS, or strictly newer SAME_POLICY version)
            for u, v, data in self.tpcg.graph.edges(data=True):
                rel = data.get("relationship", "")
                is_strictly_newer_same_policy = False
                if rel == "SAME_POLICY":
                    u_node = self.tpcg.get_node(u) or {}
                    v_node = self.tpcg.get_node(v) or {}
                    is_strictly_newer_same_policy = self.tpcg._compare_documents_chronologically(u_node, v_node) > 0
                if rel in ("SUPERSEDES", "AMENDS") or is_strictly_newer_same_policy:
                    if _doc_is_relevant(u) or _doc_is_relevant(v) or (u in distinct_doc_ids and v in distinct_doc_ids):
                        if u not in superseding_filenames:
                            superseding_filenames[u] = []
                        if v not in superseding_filenames[u]:
                            superseding_filenames[u].append(v)

            # 2. Multi-hop lineage evaluation across relevant passages present
            full_query_ctx = f"{state.get('question', '')} {draft_answer}".strip()
            for i in range(len(distinct_doc_ids)):
                for j in range(i + 1, len(distinct_doc_ids)):
                    d_a = distinct_doc_ids[i]
                    d_b = distinct_doc_ids[j]
                    prec = self.tpcg.find_authoritative_precedence(d_a, d_b, query_context=full_query_ctx)
                    if not prec:
                        continue

                    if prec.get("outcome") == "CYCLE":
                        is_relevant_cycle = not draft_answer.strip() or _doc_is_relevant(d_a) or _doc_is_relevant(d_b)
                        if is_relevant_cycle:
                            has_unresolved_cycle = True
                            cycle_reasons.append(prec.get("reason", "Circular reference detected."))
                    elif prec.get("outcome") == "SCOPE_CONFLICT":
                        is_relevant_scope = not draft_answer.strip() or _doc_is_relevant(d_a) or _doc_is_relevant(d_b)
                        if is_relevant_scope:
                            has_unresolved_scope = True
                            scope_reasons.append(prec.get("reason", "Scope conflict detected between regional amendment and global policy."))
                    elif prec.get("has_precedence") and prec.get("outcome") == "RESOLVED":
                        w_name = prec.get("winner_name") or prec.get("winner")
                        l_name = prec.get("loser_name") or prec.get("loser")
                        if w_name and l_name:
                            if w_name not in superseding_filenames:
                                superseding_filenames[w_name] = []
                            if l_name not in superseding_filenames[w_name]:
                                superseding_filenames[w_name].append(l_name)
                            explanation = prec.get("explanation")
                            if explanation and explanation not in multihop_traces:
                                multihop_traces.append(explanation)

        if (conflict_issues or supersession_issues) and superseding_filenames and not (has_unresolved_cycle or has_unresolved_scope):
            # Build resolution narrative from explicit provenance
            resolution_parts = []
            for superseder, superseded_list in superseding_filenames.items():
                resolution_parts.append(
                    f"'{superseder}' explicitly supersedes/amends: {', '.join(sorted(list(set(superseded_list))))}."
                )
            if multihop_traces:
                resolution_parts.extend(multihop_traces)

            resolution_basis = (
                "Resolved using explicit SUPERSEDES/AMENDS relationships in document metadata: "
                + " ".join(resolution_parts)
            )
            # Annotate draft with supersession note
            supersession_note = (
                f"\n\nProvenance Note: {resolution_basis} "
                "This resolution is based on explicit metadata, not on publication date alone."
            )
            final_ans = draft_answer + supersession_note + (pruning_note if pruning_note not in draft_answer else "")
            return {
                "outcome": "RESOLVED",
                "final_answer": final_ans,
                "explanation": (
                    "Conflicts were resolved using explicit supersession/amendment provenance "
                    "found in document metadata. The more authoritative document's provisions apply."
                ),
                "conflicting_evidence": [
                    {"issue": i["description"], "evidence": i["evidence"]}
                    for i in conflict_issues + supersession_issues
                ],
                "abstention_reason": "",
                "resolution_basis": resolution_basis + (" " + pruning_basis if pruning_basis else ""),
            }

        # ── Case 5: Unresolved conflict — no explicit provenance or unresolved clash
        if conflict_issues or (high_issues and not superseding_filenames) or has_unresolved_cycle or has_unresolved_scope:
            conflicting_ev = []
            for issue in (conflict_issues + high_issues)[:5]:
                conflicting_ev.append({
                    "issue_type": issue.get("issue_type", "conflict"),
                    "description": issue.get("description", ""),
                    "evidence": issue.get("evidence", ""),
                    "severity": issue.get("severity", "MEDIUM"),
                })

            for cr in cycle_reasons:
                conflicting_ev.append({
                    "issue_type": "cyclic_lineage_conflict",
                    "description": cr,
                    "evidence": cr,
                    "severity": "HIGH",
                })
            for sr in scope_reasons:
                conflicting_ev.append({
                    "issue_type": "scope_mismatch_conflict",
                    "description": sr,
                    "evidence": sr,
                    "severity": "HIGH",
                })

            basis_explanation = (
                "No explicit SUPERSEDES or AMENDS metadata found to resolve the conflict. "
                "Human review or authoritative clarification is required."
            )
            if has_unresolved_cycle:
                basis_explanation = "Circular reference detected in policy provenance graph. Cannot deterministically resolve precedence."
            elif has_unresolved_scope:
                basis_explanation = "Contradictory geographic or organizational scopes detected without governing resolution."

            return {
                "outcome": "CONFLICT",
                "final_answer": "",
                "explanation": (
                    "The documents contain conflicting rules or provisions that cannot be resolved "
                    "without explicit supersession, amendment, or authoritative clarification. "
                    "The answer is withheld to avoid presenting misleading information."
                ),
                "conflicting_evidence": conflicting_ev,
                "abstention_reason": "",
                "resolution_basis": basis_explanation,
            }

        # ── Fallback: flag with qualifications ───────────────────────────────
        fallback_note = (
            "\n\nNote: The critic identified some concerns with this answer. "
            "Please review the source documents before acting on this information."
            + (pruning_note if pruning_note not in draft_answer else "")
        )
        return {
            "outcome": "RESOLVED",
            "final_answer": draft_answer + fallback_note,
            "explanation": "Answer accepted with critic qualifications.",
            "conflicting_evidence": [],
            "abstention_reason": "",
            "resolution_basis": (pruning_basis + " " if pruning_basis else "") + "Critic issues did not rise to CONFLICT threshold.",
        }

    # ── Public run() ─────────────────────────────────────────────────────────

    def run(
        self,
        question: str,
        top_k: int = 5,
        filter_files: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        initial_state: ArbitrationState = {
            "question": question,
            "top_k": top_k,
            "filter_files": filter_files,
            "retrieved_passages": [],
            "temporal_provenance_metadata": {},
            "draft_answer": "",
            "citations": [],
            "is_sufficiently_supported": False,
            "critic_status": "ABSTAIN",
            "critic_issues": [],
            "critic_recommended_action": "",
            "outcome": "ABSTAIN",
            "final_answer": "",
            "explanation": "",
            "conflicting_evidence": [],
            "abstention_reason": "",
            "resolution_basis": "",
        }

        final_state = self.app.invoke(initial_state)

        outcome = final_state.get("outcome", "ABSTAIN")
        citations = final_state.get("citations", [])
        conflicting_evidence = final_state.get("conflicting_evidence", [])
        abstention_reason = final_state.get("abstention_reason", "")
        resolution_basis = final_state.get("resolution_basis", "")
        critic_status = final_state.get("critic_status", "ABSTAIN")
        critic_issues = final_state.get("critic_issues", [])
        temp_meta = final_state.get("temporal_provenance_metadata", {})

        self._record_query_audit(
            question=question,
            outcome=outcome,
            citations=citations,
            passages=final_state.get("retrieved_passages", []),
            conflicting_evidence=conflicting_evidence,
            abstention_reason=abstention_reason,
            resolution_basis=resolution_basis,
            critic_status=critic_status,
        )

        return {
            "question": question,
            "outcome": outcome,
            "final_answer": final_state.get("final_answer", ""),
            "explanation": final_state.get("explanation", ""),
            "citations": citations,
            "conflicting_evidence": conflicting_evidence,
            "abstention_reason": abstention_reason,
            "resolution_basis": resolution_basis,
            "draft_answer": final_state.get("draft_answer", ""),
            "critic_status": critic_status,
            "critic_issues": critic_issues,
            "temporal_provenance_metadata": temp_meta,
        }

    def _record_query_audit(
        self,
        question: str,
        outcome: str,
        citations: List[Dict[str, Any]],
        passages: List[Dict[str, Any]],
        conflicting_evidence: List[Dict[str, Any]],
        abstention_reason: str,
        resolution_basis: str,
        critic_status: str,
    ) -> None:
        """Persist every RESOLVED, CONFLICT, or ABSTAIN verdict to MetadataAuditStore."""
        if self.metadata_audit is None:
            return
        try:
            doc_ids_set = []
            seen = set()
            for item in list(citations or []) + list(passages or []):
                if not isinstance(item, dict):
                    continue
                meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                candidate = (
                    meta.get("document_identifier")
                    or item.get("saved_filename")
                    or item.get("filename")
                    or item.get("document")
                    or item.get("original_filename")
                )
                if candidate and candidate not in seen:
                    seen.add(candidate)
                    doc_ids_set.append(str(candidate))

            normalized_verdict = outcome if outcome in ("RESOLVED", "CONFLICT", "ABSTAIN") else None
            self.metadata_audit.append_audit_record(
                AuditRecord(
                    audit_id="",
                    event_type="QUERY_VERDICT",
                    verdict=normalized_verdict,
                    doc_ids=doc_ids_set,
                    query_text=question,
                    payload={
                        "critic_status": critic_status,
                        "resolution_basis": resolution_basis,
                        "abstention_reason": abstention_reason,
                        "citations_count": len(citations or []),
                        "conflicts_count": len(conflicting_evidence or []),
                    },
                )
            )
        except Exception:
            # Never fail an arbitration response because audit logging errored
            pass
