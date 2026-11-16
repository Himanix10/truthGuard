"""
Retriever & Chrono-Annotator Agent Module.
Re-exports RetrieverChronoAnnotatorAgent and related helper functions for top-level imports.
"""

from app.agents.retriever_chrono_annotator import (
    RetrieverChronoAnnotatorAgent,
    RetrieverAnnotatorState,
    split_text_into_passages,
    compute_tfidf_scores,
    compute_semantic_scores,
    compute_hybrid_rrf_scores,
    get_embedding_cache_size,
    clear_embedding_cache,
)

__all__ = [
    "RetrieverChronoAnnotatorAgent",
    "RetrieverAnnotatorState",
    "split_text_into_passages",
    "compute_tfidf_scores",
    "compute_semantic_scores",
    "compute_hybrid_rrf_scores",
    "get_embedding_cache_size",
    "clear_embedding_cache",
]

