"""
Retriever & Chrono-Annotator Agent Module for TruthGuard-Chronos.

Uses LangGraph to orchestrate a multi-step agent workflow:
  1. analyze_query: Extracts query terms, entity references, and temporal filters.
  2. retrieve_passages: Performs keyword matching / TF-IDF relevance scoring on passages.
  3. chrono_annotate: Annotates retrieved passages with temporal, metadata, and provenance attributes.
"""

import re
import math
import hashlib
import logging
from pathlib import Path
from typing import TypedDict, List, Dict, Any, Optional, Set, Union, Tuple
from pydantic import BaseModel, Field

from collections import Counter
from langgraph.graph import StateGraph, START, END

logger = logging.getLogger("truthguard.retriever")

# Global in-memory embedding cache keyed by SHA-256 hash of normalized passage text
# Maps passage_hash -> List[float] embedding vector
_PASSAGE_EMBEDDING_CACHE: Dict[str, List[float]] = {}
_PASSAGE_SPLIT_CACHE: Dict[Tuple[str, int, str], List[Dict[str, Any]]] = {}
_PASSAGE_LEXICAL_CACHE: Dict[Tuple[str, int, str], Tuple[str, Counter, int]] = {}
_SIMPLE_WORD_TERM_RE = re.compile(r"^[a-z0-9_]+$")
_WORD_EXTRACT_RE = re.compile(r"\w+")
_EMBEDDING_MODEL_INSTANCE: Any = None
_EMBEDDING_MODEL_LOAD_FAILED: bool = False


def _get_embedding_model() -> Any:
    """
    Lazily loads the FastEmbed TextEmbedding model singleton.
    If initialization or execution fails, logs a warning and marks as failed
    so subsequent calls fall back to lexical retrieval without crashing.
    """
    global _EMBEDDING_MODEL_INSTANCE, _EMBEDDING_MODEL_LOAD_FAILED
    if _EMBEDDING_MODEL_LOAD_FAILED:
        return None
    if _EMBEDDING_MODEL_INSTANCE is not None:
        return _EMBEDDING_MODEL_INSTANCE

    try:
        from fastembed import TextEmbedding
        _EMBEDDING_MODEL_INSTANCE = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
        return _EMBEDDING_MODEL_INSTANCE
    except Exception as exc:
        logger.warning(
            f"FastEmbed embedding model initialization failed: {exc}. "
            "Falling back to pure lexical TF-IDF/BM25 retrieval."
        )
        _EMBEDDING_MODEL_LOAD_FAILED = True
        return None


def get_embedding_cache_size() -> int:
    """Returns number of cached passage embeddings."""
    return len(_PASSAGE_EMBEDDING_CACHE)


def clear_embedding_cache() -> None:
    """Clears the passage embedding cache (useful in tests)."""
    global _PASSAGE_EMBEDDING_CACHE
    _PASSAGE_EMBEDDING_CACHE.clear()


def reset_embedding_model_state() -> None:
    """Resets embedding model singleton and fail flag (useful in tests)."""
    global _EMBEDDING_MODEL_INSTANCE, _EMBEDDING_MODEL_LOAD_FAILED
    _EMBEDDING_MODEL_INSTANCE = None
    _EMBEDDING_MODEL_LOAD_FAILED = False


try:
    from app.graph.tpcg import (
        TemporalProvenanceConflictGraph,
        extract_text_from_file,
        get_original_filename,
        parse_date_for_comparison,
        to_json_safe,
    )
    from app.ingestion.metadata_extractor import extract_document_metadata, DocumentMetadata
except ImportError:
    from tpcg import (
        TemporalProvenanceConflictGraph,
        extract_text_from_file,
        get_original_filename,
        parse_date_for_comparison,
        to_json_safe,
    )
    from metadata_extractor import extract_document_metadata, DocumentMetadata


# Standard English stopwords to filter during query tokenization
STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are",
    "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but",
    "by", "can", "did", "do", "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers", "herself", "him",
    "himself", "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just",
    "me", "more", "most", "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once",
    "only", "or", "other", "our", "ours", "ourselves", "out", "over", "own", "s", "same", "she",
    "should", "so", "some", "such", "t", "than", "that", "the", "their", "theirs", "them",
    "themselves", "then", "there", "these", "they", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "we", "were", "what", "when", "where", "which",
    "while", "who", "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
}

# Generic administrative / corpus filler words downweighted so substantive domain terms drive scoring
GENERIC_CORPUS_WORDS: Set[str] = {
    "policy", "policies", "entitlement", "entitlements", "guideline", "guidelines",
    "standard", "standards", "document", "documents", "rule", "rules", "section",
    "sections", "circular", "circulars", "order", "orders", "procedure", "procedures",
    "clause", "clauses", "provision", "provisions", "requirement", "requirements",
    "compliance", "corporate", "organization", "office", "applicable", "effective",
    "governing", "governs", "matter", "matters", "instruction", "instructions",
    "end", "right", "now", "today", "next", "week", "weeks", "month", "months",
    "year", "years", "day", "days", "hour", "hours", "live", "work", "working",
}

COMMON_ID_STOPWORDS: Set[str] = {
    "pol", "sec", "add", "dir", "sop", "doc", "std", "end", "leg", "ops", "dev",
    "pro", "inf", "net", "cld", "end", "2022", "2023", "2024", "2025", "2026", "2027",
}


def _is_explicit_doc_id_match(term: str, doc_id: str) -> bool:
    """Only boost doc_id when a query term looks like an actual policy identifier or code, not common words like 'end' or dates like '18'."""
    if not doc_id or not term:
        return False
    t = term.strip().lower()
    d = doc_id.strip().lower()
    if t == d:
        return True
    if "-" in t and t in d:
        return True
    if t.isdigit() or len(t) < 4 or t in COMMON_ID_STOPWORDS:
        return False
    segments = [seg for seg in re.split(r"[-_./]+", d) if seg]
    return t in segments and not t.isdigit()


def _expand_query_terms(base_terms: List[str], raw_query: str) -> List[str]:
    """Expands singular/plural forms, hyphenated components, and enterprise HR/policy domain synonyms."""
    q_low = (raw_query or "").lower()
    expanded: List[str] = list(base_terms)
    seen: Set[str] = set(base_terms)

    def _add(tok: str):
        tok_c = tok.strip().lower()
        if len(tok_c) >= 2 and tok_c not in STOPWORDS and tok_c not in seen:
            seen.add(tok_c)
            expanded.append(tok_c)

    for term in list(base_terms):
        if "-" in term:
            for part in term.split("-"):
                _add(part)
        # Lightweight plural <-> singular inflection
        if len(term) >= 4 and term.endswith("s") and not term.endswith("ss"):
            _add(term[:-1])
        elif len(term) >= 4 and not term.endswith("s") and not term.isdigit():
            _add(term + "s")
        if term.endswith("ies") and len(term) >= 5:
            _add(term[:-3] + "y")

    # Domain synonyms (HR, Travel, Leave, RTO, Referral)
    synonym_triggers = [
        (r"\b(?:carry\s*over|carryover|carried\s+over|unused)\b", ["carry-over", "carry", "over", "cap", "leave", "pl"]),
        (r"\b(?:pto|privilege\s+leave)\b", ["privilege", "leave", "pto", "pl", "accrual", "carry-over", "cap"]),
        (r"\b(?:kolkata|bengaluru|india\s+gcc)\b", ["india", "gcc", "kolkata", "bengaluru"]),
        (r"\b(?:flight|flights|business\s+class|economy\s+class|airfare)\b", ["air", "flights", "flight", "economy", "business", "class", "hours"]),
        (r"\b(?:rto|in-office|into\s+the\s+office)\b", ["rto", "in-office", "on-site", "hybrid", "days", "week", "km", "radius", "carve-out"]),
        (r"\b(?:\d+\s*km|km|radius|commute)\b", ["commute", "radius", "km", "schedule", "hybrid", "revert", "45"]),
        (r"\b(?:stipend|setup|home\s+office)\b", ["stipend", "setup", "home", "office", "discontinued"]),
        (r"\b(?:notice|resign|resigning|resignation)\b", ["notice", "period", "resignation", "resignations", "calendar", "days"]),
        (r"\b(?:l&d|learning|development|budget)\b", ["learning", "development", "l&d", "budget", "rollover", "usd"]),
        (r"\b(?:per\s+diem|meal|meals)\b", ["diem", "meal", "meals", "domestic", "international", "receipts", "usd", "inr"]),
        (r"\b(?:copilot|github)\b", ["github", "copilot", "enterprise", "repositories", "suspension", "lifted"]),
        (r"\b(?:ai/ml|ml|rag|referral)\b", ["referral", "bonus", "specialist", "specialists", "rag", "lump", "ai", "ml"]),
    ]
    for pat, syns in synonym_triggers:
        if re.search(pat, q_low):
            for s in syns:
                _add(s)

    return expanded


class RetrieverAnnotatorState(TypedDict, total=False):
    """
    State schema for the LangGraph Retriever & Chrono-Annotator Agent workflow.
    """
    question: str
    top_k: int
    filter_files: Optional[List[str]]
    query_terms: List[str]
    raw_passages: List[Dict[str, Any]]
    retrieved_passages: List[Dict[str, Any]]
    temporal_provenance_metadata: Dict[str, Any]
    error: Optional[str]


def split_text_into_passages(text: str, saved_filename: str, original_filename: str, doc_metadata: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Splits document text into citation-friendly contextual passages (paragraphs or multi-sentence blocks).
    Ensures passages are long enough to provide useful context for citation.
    """
    if not text or not text.strip():
        return []

    cache_key = (saved_filename, len(text), hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest())
    cached = _PASSAGE_SPLIT_CACHE.get(cache_key)
    if cached is not None:
        return [
            {
                "passage_id": item["passage_id"],
                "text": item["text"],
                "saved_filename": item["saved_filename"],
                "original_filename": item["original_filename"],
                "metadata": doc_metadata,
                "_lex": item["_lex"],
            }
            for item in cached
        ]

    raw_paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    passages: List[Dict[str, Any]] = []
    p_idx = 0

    def _make_passage_entry(chunk_txt: str, idx: int) -> Dict[str, Any]:
        c_lower = chunk_txt.lower()
        words = _WORD_EXTRACT_RE.findall(c_lower)
        return {
            "passage_id": f"{saved_filename}_p{idx}",
            "text": chunk_txt,
            "saved_filename": saved_filename,
            "original_filename": original_filename,
            "metadata": doc_metadata,
            "_lex": (c_lower, Counter(words), len(words) or 1),
        }

    for para in raw_paragraphs:
        # If paragraph is short, or standard length (60 - 600 chars), keep as single passage
        if len(para) <= 600:
            passages.append(_make_passage_entry(para, p_idx))
            p_idx += 1
        else:
            # For longer paragraphs, break into sentence chunks of ~300 chars with overlap
            sentences = re.split(r"(?<=[.!?])\s+", para)
            current_chunk: List[str] = []
            current_len = 0

            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                current_chunk.append(sent)
                current_len += len(sent) + 1

                if current_len >= 300:
                    chunk_text = " ".join(current_chunk)
                    passages.append(_make_passage_entry(chunk_text, p_idx))
                    p_idx += 1
                    # Keep last sentence as overlap for context continuity
                    current_chunk = [current_chunk[-1]] if len(current_chunk) > 1 else []
                    current_len = sum(len(s) + 1 for s in current_chunk)

            if current_chunk:
                chunk_text = " ".join(current_chunk)
                passages.append(_make_passage_entry(chunk_text, p_idx))
                p_idx += 1

    if len(_PASSAGE_SPLIT_CACHE) > 512:
        _PASSAGE_SPLIT_CACHE.clear()
    _PASSAGE_SPLIT_CACHE[cache_key] = passages
    return [
        {
            "passage_id": item["passage_id"],
            "text": item["text"],
            "saved_filename": item["saved_filename"],
            "original_filename": item["original_filename"],
            "metadata": doc_metadata,
            "_lex": item["_lex"],
        }
        for item in passages
    ]


def _get_lexical_entry(p: Dict[str, Any]) -> Tuple[str, Counter, int]:
    """Returns precomputed (lower_text, word_counts, num_words) for O(1) BM25 scoring."""
    lex = p.get("_lex")
    if lex is not None:
        return lex
    raw = p.get("text") or ""
    pid = str(p.get("passage_id") or "")
    key = (pid, len(raw), hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:16])
    entry = _PASSAGE_LEXICAL_CACHE.get(key)
    if entry is None:
        p_lower = raw.lower()
        words = _WORD_EXTRACT_RE.findall(p_lower)
        counts = Counter(words)
        entry = (p_lower, counts, len(words) or 1)
        if len(_PASSAGE_LEXICAL_CACHE) > 4096:
            _PASSAGE_LEXICAL_CACHE.clear()
        _PASSAGE_LEXICAL_CACHE[key] = entry
    return entry


def compute_tfidf_scores(passages: List[Dict[str, Any]], query_terms: List[str], raw_query: str) -> List[Dict[str, Any]]:
    """
    Calculates TF-IDF relevance scores between query terms and passages.
    Adds scoring bonuses for exact phrase match and identifier matches.
    """
    if not passages or not query_terms:
        return []

    total_passages = len(passages)
    simple_terms = {term: bool(_SIMPLE_WORD_TERM_RE.match(term)) for term in query_terms}
    term_regexes = {
        term: (None if is_simple else re.compile(r"\b" + re.escape(term) + r"\b"))
        for term, is_simple in simple_terms.items()
    }

    # 1. Pre-fetch cached lexical token maps & compute document frequencies in one pass
    lex_entries: List[Tuple[str, Counter, int]] = []
    doc_freq: Dict[str, int] = {term: 0 for term in query_terms}
    for p in passages:
        p_lower, counts, num_words = _get_lexical_entry(p)
        lex_entries.append((p_lower, counts, num_words))
        for term in query_terms:
            if simple_terms[term]:
                if counts.get(term, 0) > 0:
                    doc_freq[term] += 1
            else:
                if term_regexes[term].search(p_lower):
                    doc_freq[term] += 1

    # 2. Compute IDF for each query term
    idf: Dict[str, float] = {}
    for term, df in doc_freq.items():
        # Standard smoothed BM25/TF-IDF formula
        idf[term] = math.log(1.0 + (total_passages - df + 0.5) / (df + 0.5)) + 1.0

    scored_passages: List[Dict[str, Any]] = []
    clean_query = raw_query.strip().lower()
    substantive_query_terms = [t for t in query_terms if t not in GENERIC_CORPUS_WORDS]
    substantive_non_numeric = [t for t in substantive_query_terms if not t.isdigit()]
    req_terms = substantive_non_numeric or substantive_query_terms

    req_term_set = set(req_terms)
    doc_meta_match_cache: Dict[Tuple[str, str], Tuple[List[str], float, int]] = {}
    non_generic_terms = [t for t in query_terms if t not in GENERIC_CORPUS_WORDS and not t.isdigit()]
    meta_title_regexes = {t: re.compile(r"\b" + re.escape(t) + r"\b") for t in non_generic_terms if len(t) >= 4}
    broad_domain_words = {
        "days", "day", "leave", "leaves", "month", "months", "year", "years",
        "week", "weeks", "band", "employee", "employees", "global", "globally",
        "india", "gcc", "role", "roles", "work", "right", "now", "calendar", "annual",
        "standard", "current", "currently", "under", "members", "member",
    }
    rare_lexical_terms = {
        t for t in non_generic_terms
        if len(t) >= 5 and t not in broad_domain_words and 1 <= doc_freq.get(t, 0) <= 4
    }

    for p, (p_lower, counts, num_words) in zip(passages, lex_entries):
        score = 0.0
        matched_terms: List[str] = []

        for term in query_terms:
            if simple_terms[term]:
                count = counts.get(term, 0)
            else:
                count = len(term_regexes[term].findall(p_lower))
            if count > 0:
                tf = count / num_words
                # Downweight generic filler words and bare numbers so substantive domain terms drive lexical rank
                if term.isdigit():
                    term_weight = 0.12
                elif term in GENERIC_CORPUS_WORDS:
                    term_weight = 0.15
                else:
                    term_weight = 1.0
                score += tf * idf[term] * 10.0 * term_weight
                if term in rare_lexical_terms:
                    score += 2.5
                matched_terms.append(term)

        # If query has substantive terms, a passage must match at least one substantive term
        # or have exact phrase match; matching only generic words (like "policy") gives no score.
        if req_terms:
            has_substantive = any(t in matched_terms for t in req_terms)
            if not has_substantive and not (len(clean_query) > 5 and clean_query in p_lower):
                score = 0.0

        # Bonus 1: Exact phrase match
        if len(clean_query) > 5 and clean_query in p_lower:
            score += 5.0

        # Bonus 2: Document title / identifier match in passage metadata (cached per doc)
        meta = p.get("metadata", {})
        doc_id = (meta.get("document_identifier") or meta.get("policy_or_document_identifier") or "").lower()
        title = (meta.get("title") or meta.get("document_title") or "").lower()
        dm_key = (doc_id, title)
        cached_dm = doc_meta_match_cache.get(dm_key)
        if cached_dm is None:
            id_terms: List[str] = []
            title_hits = 0
            for term in non_generic_terms:
                if _is_explicit_doc_id_match(term, doc_id):
                    id_terms.append(term)
                t_re = meta_title_regexes.get(term)
                if title and t_re and t_re.search(title):
                    title_hits += 1
            cached_dm = (id_terms, len(id_terms) * 3.0, title_hits)
            doc_meta_match_cache[dm_key] = cached_dm

        id_terms, id_bonus, title_hits = cached_dm
        has_id_match = bool(id_terms)
        if id_bonus:
            score += id_bonus
            for term in id_terms:
                if term not in matched_terms:
                    matched_terms.append(term)
        if title_hits and any(t in req_term_set for t in matched_terms):
            score += title_hits * 0.8
            has_id_match = True

        # Multi-term domain coverage bonus so matching multiple distinct domain concepts beats repeating one generic term
        unique_sub_hits = sum(1 for t in req_term_set if t in matched_terms)
        if unique_sub_hits >= 2:
            score += unique_sub_hits * 1.4

        # If passage has no substantive match and no identifier match, zero score
        if req_terms and not has_id_match:
            has_substantive = any(t in matched_terms for t in req_terms)
            if not has_substantive and not (len(clean_query) > 5 and clean_query in p_lower):
                score = 0.0

        if score > 0.0 and matched_terms:
            scored_p = dict(p)
            scored_p.pop("_lex", None)
            scored_p["relevance_score"] = score
            scored_p["matched_terms"] = matched_terms
            scored_passages.append(scored_p)

    scored_passages.sort(key=lambda x: x["relevance_score"], reverse=True)
    return scored_passages


def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    """Computes cosine similarity between two float vectors."""
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def compute_semantic_scores(passages: List[Dict[str, Any]], raw_query: str) -> List[Tuple[Dict[str, Any], float]]:
    """
    Computes semantic dense similarity scores using FastEmbed with SHA-256 caching.
    Returns list of (passage_dict, semantic_score in [0.0, 1.0]).
    Falls back to empty list on model failure or empty query.
    """
    if not passages or not raw_query or not raw_query.strip():
        return []

    model = _get_embedding_model()
    if model is None:
        return []

    try:
        # 1. Embed query
        query_text = raw_query.strip()
        query_emb = list(model.embed([query_text]))[0].tolist()

        # 2. Embed passages using in-memory cache
        passages_to_embed_indices: List[int] = []
        passages_to_embed_texts: List[str] = []
        passage_hashes: List[str] = []

        for idx, p in enumerate(passages):
            text = (p.get("text") or "").strip()
            text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            passage_hashes.append(text_hash)
            if text_hash not in _PASSAGE_EMBEDDING_CACHE:
                passages_to_embed_indices.append(idx)
                passages_to_embed_texts.append(text)

        # Batch encode only unseen passages
        if passages_to_embed_texts:
            new_embeddings = list(model.embed(passages_to_embed_texts))
            for h, emb in zip([passage_hashes[i] for i in passages_to_embed_indices], new_embeddings):
                _PASSAGE_EMBEDDING_CACHE[h] = emb.tolist()

        # 3. Compute cosine similarity for each passage
        scored: List[Tuple[Dict[str, Any], float]] = []
        for p, h in zip(passages, passage_hashes):
            p_emb = _PASSAGE_EMBEDDING_CACHE.get(h)
            if p_emb is not None:
                sim = _cosine_similarity(query_emb, p_emb)
                # Clamp to [0.0, 1.0] for stability
                clamped_sim = max(0.0, min(1.0, sim))
                scored.append((p, clamped_sim))
            else:
                scored.append((p, 0.0))

        return scored
    except Exception as exc:
        logger.warning(f"Semantic scoring error: {exc}. Proceeding with lexical fallback.")
        return []


def compute_hybrid_rrf_scores(
    passages: List[Dict[str, Any]],
    query_terms: List[str],
    raw_query: str,
    rrf_k: int = 60,
    lexical_weight: float = 1.0,
    semantic_weight: float = 1.0,
) -> List[Dict[str, Any]]:
    """
    Computes hybrid ranking using Reciprocal Rank Fusion (RRF) with exact-match priority.
    
    Formula:
        RRF_Score(d) = (lexical_weight / (rrf_k + rank_lexical(d)))
                     + (semantic_weight / (rrf_k + rank_semantic(d)))
                     + exact_match_bonuses(d)

    Where:
        - rrf_k = smoothing constant (standard default: 60)
        - rank_lexical is the 1-based rank from BM25/TF-IDF scoring
        - rank_semantic is the 1-based rank from dense cosine similarity
        - exact_match_bonuses give immediate priority to exact policy IDs, dates, and titles.

    Graceful degradation:
        If semantic scoring fails or returns no scores, falls back purely to lexical TF-IDF.
    """
    if not passages:
        return []

    # 1. Compute lexical scores (TF-IDF / BM25)
    lexical_scored = compute_tfidf_scores(passages, query_terms, raw_query)
    
    # Map passage_id -> lexical rank (1-based)
    lexical_ranks: Dict[str, int] = {}
    lexical_matched_terms: Dict[str, List[str]] = {}
    for rank_idx, p in enumerate(lexical_scored, start=1):
        pid = p.get("passage_id") or str(id(p))
        lexical_ranks[pid] = rank_idx
        lexical_matched_terms[pid] = p.get("matched_terms", [])

    # 2. Compute semantic scores (Dense Cosine Similarity)
    # On large corpora (>250 passages), re-rank the top lexical candidate pool to keep query latency sub-second.
    semantic_pool = passages
    if len(passages) > 250 and len(lexical_scored) >= 8:
        semantic_pool = lexical_scored[:80]
    semantic_scored_pairs = compute_semantic_scores(semantic_pool, raw_query)
    
    # If semantic scoring failed or produced no results, fall back directly to lexical
    if not semantic_scored_pairs:
        return lexical_scored

    # Sort semantic descending by similarity score
    semantic_sorted = sorted(semantic_scored_pairs, key=lambda x: x[1], reverse=True)
    semantic_ranks: Dict[str, int] = {}
    semantic_sim_values: Dict[str, float] = {}
    for rank_idx, (p, sim) in enumerate(semantic_sorted, start=1):
        pid = p.get("passage_id") or str(id(p))
        semantic_ranks[pid] = rank_idx
        semantic_sim_values[pid] = sim

    # 3. Combine rankings via Reciprocal Rank Fusion (RRF)
    clean_query = raw_query.strip().lower()
    # Identify rare substantive query terms (appearing in <= 8 passages) so baseline clauses like gratuity/probation/sabbatical aren't drowned out
    rare_query_terms: Set[str] = set()
    for term in query_terms:
        if len(term) < 4 or term.isdigit() or term in GENERIC_CORPUS_WORDS:
            continue
        pat_rt = re.compile(r"\b" + re.escape(term) + r"\b")
        df_count = sum(1 for p_item in passages if pat_rt.search((p_item.get("text") or "").lower()))
        if 1 <= df_count <= 8:
            rare_query_terms.add(term)
    hybrid_scored: List[Dict[str, Any]] = []

    for p in passages:
        pid = p.get("passage_id") or str(id(p))
        p_text_lower = (p.get("text") or "").lower()

        # Reciprocal rank components
        rrf_score = 0.0
        has_signal = False

        if pid in lexical_ranks:
            l_rank = lexical_ranks[pid]
            rrf_score += lexical_weight / (rrf_k + l_rank)
            has_signal = True

        if pid in semantic_ranks:
            s_sim = semantic_sim_values[pid]
            # Require meaningful semantic similarity: 0.25 if lexical match exists, >= 0.38 if pure semantic
            min_thresh = 0.25 if pid in lexical_ranks else 0.38
            if s_sim >= min_thresh:
                s_rank = semantic_ranks[pid]
                rrf_score += semantic_weight / (rrf_k + s_rank)
                has_signal = True

        if not has_signal or rrf_score <= 0.0:
            continue

        # 4. Exact-Match Priority & Metadata Bonuses
        # Preserves priority for policy identifiers, section codes, dates, and titles
        meta = p.get("metadata", {})
        doc_id = (meta.get("document_identifier") or meta.get("policy_or_document_identifier") or "").lower()
        title = (meta.get("title") or meta.get("document_title") or "").lower()

        # Exact policy identifier / code match bonus + rare subject term exact bonus
        if not hasattr(compute_hybrid_rrf_scores, "_dummy"):
            pass
        id_matched_tokens: List[str] = []
        title_bonus = 0.0
        for term in query_terms:
            if term in GENERIC_CORPUS_WORDS or term.isdigit():
                continue
            if _is_explicit_doc_id_match(term, doc_id):
                rrf_score += 0.05
                id_matched_tokens.append(term)
            if title and len(term) >= 4 and re.search(r"\b" + re.escape(term) + r"\b", title):
                title_bonus = min(0.015, title_bonus + 0.006)
            if term in rare_query_terms and re.search(r"\b" + re.escape(term) + r"\b", p_text_lower):
                rrf_score += 0.03
        rrf_score += title_bonus

        # Exact verbatim phrase match in passage text bonus
        if len(clean_query) > 5 and clean_query in p_text_lower:
            rrf_score += 0.05

        matched_terms = list(lexical_matched_terms.get(pid, []))
        for t in id_matched_tokens:
            if t not in matched_terms:
                matched_terms.append(t)
        if not matched_terms and query_terms:
            # Add semantic match indicator if no exact keywords matched
            matched_terms = [t for t in query_terms if t in p_text_lower]
            if not matched_terms:
                matched_terms = ["semantic_match"]

        scored_p = dict(p)
        scored_p.pop("_lex", None)
        scored_p["relevance_score"] = rrf_score * 100.0  # Scale for display
        scored_p["matched_terms"] = matched_terms
        scored_p["hybrid_meta"] = {
            "lexical_rank": lexical_ranks.get(pid),
            "semantic_rank": semantic_ranks.get(pid),
            "semantic_similarity": round(semantic_sim_values.get(pid, 0.0), 4),
        }
        hybrid_scored.append(scored_p)

    # Sort descending by hybrid relevance score
    hybrid_scored.sort(key=lambda x: x["relevance_score"], reverse=True)
    return hybrid_scored



class RetrieverChronoAnnotatorAgent:
    """
    LangGraph Agent responsible for retrieving relevant contextual passages from
    uploaded documents and annotating them with temporal and provenance metadata.
    """

    def __init__(
        self,
        tpcg: Optional[TemporalProvenanceConflictGraph] = None,
        upload_dir: Optional[Path] = None,
    ):
        self.upload_dir = upload_dir or (Path(__file__).resolve().parent.parent.parent / "uploads")
        if tpcg is None:
            self.tpcg = TemporalProvenanceConflictGraph()
            self.tpcg.build_from_directory(self.upload_dir)
        else:
            self.tpcg = tpcg
        self.workflow = self._build_langgraph_workflow()
        self.app = self.workflow.compile()

    def _build_langgraph_workflow(self) -> StateGraph:
        """Assembles the LangGraph StateGraph pipeline."""
        workflow = StateGraph(RetrieverAnnotatorState)

        workflow.add_node("analyze_query", self._analyze_query_node)
        workflow.add_node("retrieve_passages", self._retrieve_passages_node)
        workflow.add_node("chrono_annotate", self._chrono_annotate_node)

        workflow.add_edge(START, "analyze_query")
        workflow.add_edge("analyze_query", "retrieve_passages")
        workflow.add_edge("retrieve_passages", "chrono_annotate")
        workflow.add_edge("chrono_annotate", END)

        return workflow

    def _analyze_query_node(self, state: RetrieverAnnotatorState) -> Dict[str, Any]:
        """
        Step 1: Analyzes user question and extracts search keywords.
        """
        question = state.get("question", "")
        if not question or not question.strip():
            return {"query_terms": []}

        # Tokenize query into alphanumeric words and expand domain/plural variants
        raw_words = re.findall(r"\b[A-Za-z0-9_-]+\b", question.lower())
        base_terms = [w for w in raw_words if w not in STOPWORDS and len(w) >= 2]

        # If all words were stopwords, fallback to all words with len >= 2
        if not base_terms:
            base_terms = [w for w in raw_words if len(w) >= 2]

        query_terms = _expand_query_terms(base_terms, question)
        return {"query_terms": query_terms}

    def _retrieve_passages_node(self, state: RetrieverAnnotatorState) -> Dict[str, Any]:
        """
        Step 2: Collects uploaded document passages and scores them using TF-IDF.
        """
        query_terms = state.get("query_terms", [])
        question = state.get("question", "")
        top_k = state.get("top_k", 5)
        filter_files = state.get("filter_files")

        clean_filters = {f.strip().upper() for f in filter_files} if filter_files else None
        q_lower = (question or "").lower()
        allows_draft_query = bool(
            clean_filters
            or re.search(r"\b(?:draft|unratified|proposed|proposal|preview|v4\.0|hr-pol-2026-draft|pending\s+board\s+ratification)\b", q_lower)
        )
        allows_historical_query = bool(
            clean_filters
            or re.search(r"\b(?:superseded|previous|prior|older|historical|v1\.0|v2\.1|2022|2024|compare|lineage|history)\b", q_lower)
        )

        # Gather documents from TPCG graph or directory
        all_passages: List[Dict[str, Any]] = []
        draft_passages_fallback: List[Dict[str, Any]] = []

        if self.tpcg and self.tpcg.node_count > 0:
            for node_id in self.tpcg.graph.nodes:
                data = self.tpcg.graph.nodes[node_id]
                orig_name = data.get("original_filename") or data.get("filename") or node_id
                saved_name = data.get("saved_filename") or node_id
                doc_status = (data.get("document_status") or "ACTIVE").upper()

                if clean_filters:
                    if (
                        node_id.upper() not in clean_filters
                        and orig_name.upper() not in clean_filters
                        and saved_name.upper() not in clean_filters
                    ):
                        continue

                text = data.get("raw_text")
                if text is None and not data.get("_raw_text_checked"):
                    file_p = self.upload_dir / saved_name
                    if file_p.exists():
                        text = extract_text_from_file(file_p) or ""
                    else:
                        text = ""
                    data["raw_text"] = text
                    data["_raw_text_checked"] = True
                elif not text and not data.get("_raw_text_checked"):
                    file_p = self.upload_dir / saved_name
                    if file_p.exists():
                        text = extract_text_from_file(file_p) or ""
                        data["raw_text"] = text
                    data["_raw_text_checked"] = True

                doc_meta = {
                    "filename": orig_name,
                    "saved_filename": saved_name,
                    "document_title": data.get("title") or data.get("document_title"),
                    "effective_date": data.get("effective_date"),
                    "issue_date": data.get("issue_date") or data.get("publication_or_issue_date"),
                    "version": data.get("version") or data.get("version_number"),
                    "scope": data.get("scope") or data.get("geographic_or_organizational_scope"),
                    "document_identifier": data.get("document_identifier") or data.get("policy_or_document_identifier"),
                    "amendment_status": data.get("amendment_status", False),
                    "parent_policy_identifier": data.get("parent_policy_identifier"),
                    "document_status": doc_status,
                }

                passages = split_text_into_passages(text or "", saved_name, orig_name, doc_meta)
                if doc_status == "DRAFT" and not allows_draft_query:
                    draft_passages_fallback.extend(passages)
                else:
                    all_passages.extend(passages)
        else:
            # Fallback directly to files in UPLOAD_DIR
            allowed_exts = {".pdf", ".txt"}
            for f_path in sorted(self.upload_dir.iterdir()):
                if not f_path.is_file() or f_path.name.startswith(".") or f_path.suffix.lower() not in allowed_exts:
                    continue
                orig_name = get_original_filename(f_path.name)
                saved_name = f_path.name

                if clean_filters:
                    if orig_name.upper() not in clean_filters and saved_name.upper() not in clean_filters:
                        continue

                text = extract_text_from_file(f_path)
                meta_obj = extract_document_metadata(text, orig_name)
                meta_dict = meta_obj.model_dump()
                doc_status = (meta_dict.get("document_status") or "ACTIVE").upper()
                doc_meta = {
                    "filename": orig_name,
                    "saved_filename": saved_name,
                    "document_title": meta_dict.get("document_title"),
                    "effective_date": meta_dict.get("effective_date"),
                    "issue_date": meta_dict.get("publication_or_issue_date"),
                    "version": meta_dict.get("version_number"),
                    "scope": meta_dict.get("geographic_or_organizational_scope"),
                    "document_identifier": meta_dict.get("policy_or_document_identifier"),
                    "amendment_status": meta_dict.get("appears_amendment_or_replacement", False),
                    "parent_policy_identifier": meta_dict.get("referenced_parent_or_previous_policy_identifier"),
                    "document_status": doc_status,
                }

                passages = split_text_into_passages(text, saved_name, orig_name, doc_meta)
                if doc_status == "DRAFT" and not allows_draft_query:
                    draft_passages_fallback.extend(passages)
                else:
                    all_passages.extend(passages)

        if not all_passages and draft_passages_fallback:
            all_passages = draft_passages_fallback

        # Score passages with Hybrid Reciprocal Rank Fusion (Lexical + Semantic)
        scored = compute_hybrid_rrf_scores(all_passages, query_terms, question)
        # If hybrid scoring yields no passages but all_passages exist, fall back to pure lexical
        if not scored and all_passages:
            scored = compute_tfidf_scores(all_passages, query_terms, question)

        # Provenance-aware ranking adjustment and graph-guided neighbor expansion:
        # 1) When a retrieved document has incoming ACTIVE SUPERSEDES/AMENDS authorities in TPCG,
        #    also surface the matching section from those authoritative successors/amendments.
        # 2) Keep superseded versions below active/amending authorities for current queries.
        if scored and self.tpcg and self.tpcg.node_count > 0 and not allows_historical_query:
            lineage_cache: Dict[str, Dict[str, Any]] = {}
            active_text_blobs: List[str] = []
            for p in all_passages:
                sn = p.get("saved_filename") or p.get("metadata", {}).get("saved_filename")
                if sn and self.tpcg.graph.has_node(sn):
                    if sn not in lineage_cache:
                        lineage_cache[sn] = self.tpcg.get_multihop_lineage(sn)
                    if not lineage_cache[sn].get("is_superseded"):
                        active_text_blobs.append((p.get("text") or "").lower())
                else:
                    active_text_blobs.append((p.get("text") or "").lower())
            active_joined = "\n".join(active_text_blobs)
            inherited_only_terms = [
                t for t in query_terms
                if len(t) >= 5 and not t.isdigit() and t not in GENERIC_CORPUS_WORDS
                and not re.search(r"\b" + re.escape(t) + r"\b", active_joined)
            ]

            low_signal_terms = GENERIC_CORPUS_WORDS | {
                "india", "gcc", "global", "band", "days", "day", "year", "years",
                "right", "now", "role", "roles", "submit", "submitted", "june", "december", "january",
                "remote", "maximum", "hybrid", "schedule", "current", "employees", "employee",
            }
            for item in scored:
                s_name = item.get("saved_filename") or item.get("metadata", {}).get("saved_filename")
                if not s_name or not self.tpcg.graph.has_node(s_name):
                    continue
                if s_name not in lineage_cache:
                    lineage_cache[s_name] = self.tpcg.get_multihop_lineage(s_name)
                lin = lineage_cache[s_name]
                if lin.get("is_superseded"):
                    item_low = (item.get("text") or "").lower()
                    has_inherited_only = any(re.search(r"\b" + re.escape(t) + r"\b", item_low) for t in inherited_only_terms)
                    if not has_inherited_only:
                        item["relevance_score"] = float(item.get("relevance_score", 0.0)) * 0.45
                elif lin.get("supersedes") or lin.get("amends"):
                    has_substantive_match = any(
                        t not in low_signal_terms and not t.isdigit()
                        for t in (item.get("matched_terms") or [])
                    )
                    if has_substantive_match:
                        item["relevance_score"] = float(item.get("relevance_score", 0.0)) * 1.45
            scored.sort(key=lambda x: x.get("relevance_score", 0.0), reverse=True)

            # Graph-guided neighbor expansion from top hits' incoming AMENDS/SUPERSEDES parents
            top_seed_docs = []
            seen_seed_docs: Set[str] = set()
            for item in scored[:10]:
                s_name = item.get("saved_filename") or item.get("metadata", {}).get("saved_filename")
                if s_name and s_name not in seen_seed_docs and self.tpcg.graph.has_node(s_name):
                    seen_seed_docs.add(s_name)
                    top_seed_docs.append((s_name, item))
                    if len(top_seed_docs) >= 4:
                        break

            existing_pids = {item.get("passage_id") for item in scored[:top_k]}
            extra_candidates: List[Dict[str, Any]] = []
            for seed_doc, seed_item in top_seed_docs:
                # Extract narrow non-generic context cues from the seed passage (only if also domain-aligned)
                seed_words = [
                    w for w in re.findall(r"\b[a-z]{4,}\b", (seed_item.get("text") or "").lower())
                    if w not in STOPWORDS and w not in GENERIC_CORPUS_WORDS
                    and w not in {"vanguard", "global", "india", "kolkata", "bengaluru", "london", "new", "york"}
                ]
                seed_cues = list(dict.fromkeys(query_terms + seed_words[:8]))
                # Expand 1-hop and 2-hop authoritative AMENDS/SUPERSEDES/SAME_POLICY ancestors (e.g. v3.0 <- ED-2026-07 <- HR-BRD-2026-12)
                anc_docs: List[str] = []
                seen_anc: Set[str] = {seed_doc}
                frontier = [seed_doc]
                for _hop in range(2):
                    next_frontier: List[str] = []
                    for cur_doc in frontier:
                        for pred in self.tpcg.graph.predecessors(cur_doc):
                            e_data = self.tpcg.graph.get_edge_data(pred, cur_doc) or {}
                            if e_data.get("relationship") in ("SUPERSEDES", "AMENDS", "SAME_POLICY") and pred not in seen_anc:
                                seen_anc.add(pred)
                                anc_docs.append(pred)
                                next_frontier.append(pred)
                    frontier = next_frontier
                for pred in anc_docs:
                    pred_node = self.tpcg.graph.nodes.get(pred, {})
                    if (pred_node.get("document_status") or "ACTIVE").upper() == "DRAFT" and not allows_draft_query:
                        continue
                    if clean_filters:
                        p_orig = (pred_node.get("original_filename") or pred).upper()
                        if pred.upper() not in clean_filters and p_orig not in clean_filters:
                            continue
                    pred_passages = [
                        p for p in all_passages
                        if (p.get("saved_filename") or p.get("metadata", {}).get("saved_filename")) == pred
                    ]
                    if not pred_passages:
                        continue
                    neighbor_scored = compute_tfidf_scores(pred_passages, seed_cues, question)
                    for nb in neighbor_scored[:2]:
                        q_hits = sum(
                            1 for t in query_terms
                            if not t.isdigit() and t not in GENERIC_CORPUS_WORDS
                            and t not in {"india", "gcc", "kolkata", "bengaluru"}
                            and re.search(r"\b" + re.escape(t) + r"\b", nb["text"].lower())
                        )
                        if q_hits >= 1 and nb.get("passage_id") not in existing_pids:
                            boosted = dict(nb)
                            boosted["relevance_score"] = max(
                                float(nb.get("relevance_score", 0.0)) * 1.35,
                                float(seed_item.get("relevance_score", 0.0)) * 1.05,
                            )
                            boosted["matched_terms"] = list(dict.fromkeys(list(nb.get("matched_terms", [])) + [t for t in query_terms if re.search(r"\b" + re.escape(t) + r"\b", nb["text"].lower())]))
                            extra_candidates.append(boosted)
                            existing_pids.add(nb.get("passage_id"))

            if extra_candidates:
                by_pid: Dict[str, Dict[str, Any]] = {item.get("passage_id"): item for item in scored}
                for ex in extra_candidates:
                    pid = ex.get("passage_id")
                    if pid not in by_pid or ex["relevance_score"] > by_pid[pid]["relevance_score"]:
                        by_pid[pid] = ex
                scored = sorted(by_pid.values(), key=lambda x: x.get("relevance_score", 0.0), reverse=True)

        selected = scored[:top_k]

        return {
            "raw_passages": all_passages,
            "retrieved_passages": selected,
        }

    def _chrono_annotate_node(self, state: RetrieverAnnotatorState) -> Dict[str, Any]:
        """
        Step 3: Annotates retrieved passages with complete temporal and provenance metadata.
        """
        passages = state.get("retrieved_passages", [])
        annotated: List[Dict[str, Any]] = []

        distinct_docs: Set[str] = set()
        earliest_date = None
        latest_date = None
        doc_identifiers: Set[str] = set()
        contains_superseded = False

        for p in passages:
            meta = p.get("metadata", {})
            saved_name = p.get("saved_filename") or meta.get("saved_filename")
            orig_name = p.get("original_filename") or meta.get("filename")

            distinct_docs.add(orig_name)

            # Dates
            eff_date = meta.get("effective_date")
            iss_date = meta.get("issue_date")
            doc_id = meta.get("document_identifier")
            if doc_id:
                doc_identifiers.add(doc_id)

            for d_str in (eff_date, iss_date):
                parsed = parse_date_for_comparison(d_str)
                if parsed:
                    if earliest_date is None or parsed < earliest_date:
                        earliest_date = parsed
                    if latest_date is None or parsed > latest_date:
                        latest_date = parsed

            # Look up multi-hop provenance in TPCG graph if available
            supersedes_list: List[str] = []
            superseded_by_list: List[str] = []
            amends_list: List[str] = []
            amended_by_list: List[str] = []
            is_superseded = False
            is_amended = False
            policy_status = "ACTIVE"
            governing_policy = orig_name

            if self.tpcg and saved_name and self.tpcg.graph.has_node(saved_name):
                # Use multi-hop lineage traversal across authoritative relationships
                multihop = self.tpcg.get_multihop_lineage(saved_name)
                supersedes_list = multihop.get("supersedes", [])
                superseded_by_list = multihop.get("superseded_by", [])
                amends_list = multihop.get("amends", [])
                amended_by_list = multihop.get("amended_by", [])
                is_superseded = multihop.get("is_superseded", False)
                is_amended = multihop.get("is_amended", False)
                policy_status = multihop.get("status", "ACTIVE")
                governing_policy = multihop.get("governing_document_name") or orig_name

                if is_superseded:
                    contains_superseded = True

            annotated.append({
                "passage_id": p.get("passage_id"),
                "text": p.get("text"),
                "relevance_score": round(float(p.get("relevance_score", 0.0)), 4),
                "matched_terms": p.get("matched_terms", []),
                "metadata": {
                    "filename": orig_name,
                    "saved_filename": saved_name,
                    "document_title": meta.get("document_title"),
                    "effective_date": eff_date,
                    "issue_date": iss_date,
                    "version": meta.get("version"),
                    "scope": meta.get("scope"),
                    "document_identifier": doc_id,
                    "document_status": meta.get("document_status", "ACTIVE"),
                },
                "provenance": {
                    "amendment_status": meta.get("amendment_status", False),
                    "parent_policy_identifier": meta.get("parent_policy_identifier"),
                    "supersedes": supersedes_list,
                    "superseded_by": superseded_by_list,
                    "amends": amends_list,
                    "amended_by": amended_by_list,
                    "has_amendments": is_amended or len(amended_by_list) > 0,
                    "policy_status": policy_status,
                    "governing_policy": governing_policy,
                    "is_superseded_warning": is_superseded,
                },
            })

        temporal_provenance_metadata = {
            "documents_consulted": len(distinct_docs),
            "total_passages_evaluated": len(state.get("raw_passages", [])),
            "earliest_effective_date": earliest_date.isoformat() if earliest_date else None,
            "latest_effective_date": latest_date.isoformat() if latest_date else None,
            "relevant_document_identifiers": sorted(list(doc_identifiers)),
            "contains_superseded_passages": contains_superseded,
        }

        return {
            "retrieved_passages": annotated,
            "temporal_provenance_metadata": temporal_provenance_metadata,
        }

    def run(self, question: str, top_k: int = 5, filter_files: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Executes the LangGraph agent workflow end-to-end and returns structured results.
        """
        initial_state: RetrieverAnnotatorState = {
            "question": question,
            "top_k": top_k,
            "filter_files": filter_files,
            "query_terms": [],
            "raw_passages": [],
            "retrieved_passages": [],
            "temporal_provenance_metadata": {},
        }

        final_state = self.app.invoke(initial_state)

        return {
            "question": final_state.get("question", question),
            "passages_count": len(final_state.get("retrieved_passages", [])),
            "retrieved_passages": final_state.get("retrieved_passages", []),
            "temporal_provenance_metadata": final_state.get("temporal_provenance_metadata", {}),
        }

