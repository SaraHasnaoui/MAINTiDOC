import math
from rag.retriever import hybrid_search

# Jeu de test initial (extensible vers ~150 scenarios pour la soutenance)
BENCHMARK = [
    {
        "question": "Que signifie le voyant orange fixe sur PMP-001 ?",
        "user_groups": ["pompes"],
        "relevant_ids": {"manuel_pompe_a:p1_txt_0"},
    },
    {
        "question": "Que faire si le voyant orange clignote sur la pompe ?",
        "user_groups": ["pompes"],
        "relevant_ids": {"manuel_pompe_a:p1_txt_0"},
    },
    {
        "question": "Quelle est la periodicite de remplacement des joints d'etancheite ?",
        "user_groups": ["pompes"],
        "relevant_ids": {"manuel_pompe_a:p2_txt_0"},
    },
    {
        "question": "Que faire si la temperature depasse 85 C ou bruit metallique ?",
        "user_groups": ["pompes"],
        "relevant_ids": {"manuel_pompe_a:p2_txt_0"},
    },
]


def _hit_id(hit: dict) -> str:
    return f"{hit['document_id']}:{hit['element_id']}"


def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    return 1.0 if any(r in relevant for r in retrieved[:k]) else 0.0


def ndcg_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    dcg = 0.0
    for i, item in enumerate(retrieved[:k], start=1):
        if item in relevant:
            dcg += 1.0 / math.log2(i + 1)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), k) + 1))
    return dcg / idcg if idcg > 0 else 0.0


def mrr_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    for i, item in enumerate(retrieved[:k], start=1):
        if item in relevant:
            return 1.0 / i
    return 0.0


def run_evaluation(use_reranker: bool = False) -> dict:
    r5_scores, ndcg5_scores, mrr10_scores = [], [], []
    for case in BENCHMARK:
        hits = hybrid_search(
            query=case["question"],
            user_groups=case["user_groups"],
            top_k=10,
            use_reranker=use_reranker,
        )
        ids = [_hit_id(h) for h in hits]
        rel = case["relevant_ids"]
        r5_scores.append(recall_at_k(ids, rel, 5))
        ndcg5_scores.append(ndcg_at_k(ids, rel, 5))
        mrr10_scores.append(mrr_at_k(ids, rel, 10))

    n = len(BENCHMARK)
    return {
        "nb_scenarios": n,
        "use_reranker": use_reranker,
        "Recall@5": round(sum(r5_scores) / n, 4),
        "nDCG@5": round(sum(ndcg5_scores) / n, 4),
        "MRR@10": round(sum(mrr10_scores) / n, 4),
    }


if __name__ == "__main__":
    print(run_evaluation(use_reranker=False))
