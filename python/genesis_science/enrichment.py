import numpy as np

from .statistics import bh


def enrichment_score(ranked, members):
    hits = np.array([g in members for g, _ in ranked])
    if not hits.any() or hits.all():
        return 0.0, []
    weights = np.array([abs(t) for _, t in ranked]) * hits
    if weights.sum() == 0:
        weights = hits.astype(float)
    running = np.cumsum(weights / weights.sum() - (~hits) / (~hits).sum())
    peak = int(np.argmax(np.abs(running)))
    score = float(running[peak])
    edge = [
        g for i, (g, _) in enumerate(ranked) if hits[i] and (i <= peak if score >= 0 else i > peak)
    ]
    return score, edge


def enrich(rows, gene_sets, seed, permutations=200):
    ranked = sorted([(r["gene"], r["t_statistic"]) for r in rows], key=lambda v: -v[1])
    rng = np.random.default_rng(seed)
    names = np.array([g for g, _ in ranked])
    result = []
    for name, members in gene_sets["sets"].items():
        members = set(members)
        if len(members.intersection(names)) < 3:
            continue
        score, edge = enrichment_score(ranked, members)
        null = np.array(
            [
                enrichment_score(
                    list(zip(rng.permutation(names), [t for _, t in ranked], strict=True)), members
                )[0]
                for _ in range(permutations)
            ]
        )
        same = null[null >= 0] if score >= 0 else -null[null < 0]
        denominator = float(same.mean()) if len(same) else 0
        result.append(
            {
                "name": name,
                "es": score,
                "nes": score / denominator if denominator > 0 else 0,
                "p_value": float((1 + np.sum(same >= abs(score))) / (1 + len(same))),
                "leading_edge": edge,
                "permutations": permutations,
            }
        )
    for row, q in zip(result, bh([r["p_value"] for r in result]), strict=True):
        row["q_value"] = float(q)
    return {
        "method": "Exploratory preranked gene-label permutation",
        "synthetic_sets": True,
        "version": gene_sets["version"],
        "rows": result,
        "limitations": "Teaching sets; ignores gene correlation; not GSEA; no pathway replication",
    }
