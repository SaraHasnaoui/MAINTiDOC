from functools import lru_cache
import re

from qdrant_client.models import FieldCondition, Filter, MatchAny
from sentence_transformers import CrossEncoder

from rag.vector_store import COLLECTION_NAME, get_qdrant_client, search_text

RERANKER_MODEL_NAME = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
STOPWORDS_FR = {
    "le", "la", "les", "de", "du", "des", "un", "une", "et", "ou",
    "est", "sont", "que", "qui", "quoi", "sur", "pour", "par", "dans",
    "avec", "sans", "ce", "cet", "cette", "ces", "mon", "ma", "mes",
}


def _tokenize_fr(text: str) -> set[str]:
    tokens = re.findall(r"[a-zA-Z0-9À-ÿ-]+", text.lower())
    return {t for t in tokens if len(t) >= 2 and t not in STOPWORDS_FR}


def _doc_key(hit: dict) -> str:
    return f"{hit.get('document_id')}:{hit.get('version')}:{hit.get('element_id')}"


def search_lexical(
    query: str,
    user_groups: list[str],
    top_k: int = 5,
    equipment_type: str | None = None,
) -> list[dict]:
    """Recherche lexicale simple sur les passages autorisés dans Qdrant."""
    if not user_groups:
        return []

    query_tokens = _tokenize_fr(query)
    if not query_tokens:
        return []

    must_conditions = [
        FieldCondition(key="allowed_groups", match=MatchAny(any=user_groups))
    ]
    if equipment_type:
        must_conditions.append(
            FieldCondition(key="equipment_type", match=MatchAny(any=[equipment_type]))
        )

    client = get_qdrant_client()
    points, _ = client.scroll(
        collection_name=COLLECTION_NAME,
        scroll_filter=Filter(must=must_conditions),
        limit=200,
        with_payload=True,
        with_vectors=False,
    )

    scored: list[dict] = []
    for pt in points:
        payload = pt.payload or {}
        content = payload.get("content", "")
        content_tokens = _tokenize_fr(content)
        overlap = len(query_tokens & content_tokens)
        if overlap > 0:
            score = overlap / len(query_tokens)
            scored.append(
                {
                    "score": round(score, 4),
                    "document_id": payload.get("document_id"),
                    "version": payload.get("version"),
                    "page": payload.get("page"),
                    "element_id": payload.get("element_id"),
                    "equipment_type": payload.get("equipment_type"),
                    "content": content,
                }
            )

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def reciprocal_rank_fusion(ranked_lists: list[list[dict]], k: int = 60) -> list[dict]:
    """Fusionne plusieurs listes ordonnées avec Reciprocal Rank Fusion."""
    rrf_scores: dict[str, float] = {}
    items_by_key: dict[str, dict] = {}

    for results in ranked_lists:
        for rank, item in enumerate(results, start=1):
            key = _doc_key(item)
            rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (k + rank)
            if key not in items_by_key:
                items_by_key[key] = dict(item)

    fused: list[dict] = []
    for key, score in sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True):
        entry = items_by_key[key]
        entry["rrf_score"] = round(score, 6)
        fused.append(entry)
    return fused


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder:
    """Charge le reranker multilingue à la demande uniquement."""
    return CrossEncoder(RERANKER_MODEL_NAME, device="cpu")


def hybrid_search(
    query: str,
    user_groups: list[str],
    top_k: int = 5,
    equipment_type: str | None = None,
    use_reranker: bool = False,
) -> list[dict]:
    """Recherche hybride (vectorielle + lexicale) fusionnée par RRF, avec reranking optionnel."""
    vec_hits = search_text(
        query=query,
        user_groups=user_groups,
        top_k=max(top_k * 2, 10),
        equipment_type=equipment_type,
    )
    lex_hits = search_lexical(
        query=query,
        user_groups=user_groups,
        top_k=max(top_k * 2, 10),
        equipment_type=equipment_type,
    )

    fused = reciprocal_rank_fusion([vec_hits, lex_hits])
    candidates = fused[: max(top_k * 2, 10)]

    if use_reranker and candidates:
        reranker = get_reranker()
        pairs = [(query, c["content"]) for c in candidates]
        scores = reranker.predict(pairs)
        for c, s in zip(candidates, scores):
            c["rerank_score"] = round(float(s), 4)
        candidates.sort(key=lambda x: x["rerank_score"], reverse=True)

    return candidates[:top_k]
