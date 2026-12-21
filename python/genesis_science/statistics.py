import numpy as np
from scipy.stats import t as student_t

from .common import GateError
from .data import audit, design


def bh(p_values):
    p = np.asarray(p_values, dtype=float)
    if p.ndim != 1 or not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise GateError("invalid_p_value", "p-values must be finite and in [0, 1]")
    if len(p) == 0:
        return p
    order = np.argsort(p, kind="stable")
    adjusted = np.minimum.accumulate((p[order] * len(p) / np.arange(1, len(p) + 1))[::-1])[::-1]
    out = np.empty_like(p)
    out[order] = np.minimum(adjusted, 1)
    return out


def fit(x, y):
    if np.linalg.matrix_rank(x) != x.shape[1] or len(x) <= x.shape[1]:
        raise GateError("confounded_design", "Cannot fit rank-deficient or saturated design")
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residuals = y - x @ beta
    df = len(x) - x.shape[1]
    variance = np.sum(residuals**2, axis=0) / df
    se = np.sqrt(variance * np.linalg.inv(x.T @ x)[1, 1])
    if np.any(se <= np.finfo(float).eps):
        raise GateError("zero_variance", "A gene has no residual variance; inference is undefined")
    effect = beta[1]
    statistic = effect / se
    p = np.maximum(2 * student_t.sf(np.abs(statistic), df), np.finfo(float).tiny)
    radius = student_t.ppf(0.975, df) * se
    return effect, statistic, p, effect - radius, effect + radius


def bootstrap_stability(x, y, effects, count, seed):
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(x[:, 1] == g) for g in (0, 1)]
    matches, valid = np.zeros(y.shape[1]), 0
    for _ in range(count):
        idx = np.concatenate([rng.choice(g, len(g), replace=True) for g in groups])
        if np.linalg.matrix_rank(x[idx]) != x.shape[1]:
            continue
        resampled = np.linalg.lstsq(x[idx], y[idx], rcond=None)[0][1]
        matches += np.sign(resampled) == np.sign(effects)
        valid += 1
    if valid < count * 0.9:
        raise GateError("unstable_bootstrap", "Too many non-identifiable bootstrap resamples")
    return matches / valid, valid


def discover(cohort, plan, manifest=None):
    qc = audit(cohort, manifest)
    x, y = design(cohort), np.asarray(cohort["expression"])
    effect, t, p, lo, hi = fit(x, y)
    adjusted = bh(p)
    stability, valid = bootstrap_stability(x, y, effect, plan["bootstrap_iterations"], plan["seed"])
    rows = []
    for i, gene in enumerate(cohort["genes"]):
        eligible = bool(
            adjusted[i] <= plan["fdr"]
            and abs(effect[i]) >= plan["min_effect"]
            and stability[i] >= plan["min_stability"]
        )
        rows.append(
            {
                "gene": gene,
                "effect": float(effect[i]),
                "t_statistic": float(t[i]),
                "p_value": float(p[i]),
                "q_value": float(adjusted[i]),
                "ci_low": float(lo[i]),
                "ci_high": float(hi[i]),
                "stability": float(stability[i]),
                "eligible": eligible,
                "score": float(0.5 * min(abs(effect[i]), 1) + 0.3 * stability[i] + 0.2),
            }
        )
    return {
        "method": "OLS / Student t / BH",
        "synthetic": cohort["synthetic"],
        "qc": qc,
        "bootstrap_valid": valid,
        "rows": rows,
    }


def replicate(cohort, registry, plan):
    audit(cohort)
    locked = registry["candidates"]
    wanted = {candidate["gene"] for candidate in locked}
    columns = [i for i, gene in enumerate(cohort["genes"]) if gene in wanted]
    lookup = {cohort["genes"][column]: i for i, column in enumerate(columns)}
    if columns:
        expression = np.asarray(cohort["expression"])[:, columns]
        effect, t, p, lo, hi = fit(design(cohort), expression)
    adjusted = bh([float(p[lookup[c["gene"]]]) if c["gene"] in lookup else 1 for c in locked])
    rows = []
    for candidate, q in zip(locked, adjusted, strict=True):
        gene = candidate["gene"]
        if gene not in lookup:
            rows.append(
                {
                    "gene": gene,
                    "status": "inconclusive",
                    "reason": "Gene absent in holdout",
                    "p_value": 1.0,
                    "q_value": float(q),
                    "effect": None,
                    "ci_low": None,
                    "ci_high": None,
                }
            )
            continue
        i = lookup[gene]
        matched = bool(np.sign(effect[i]) == candidate["direction"])
        rows.append(
            {
                "gene": gene,
                "effect": float(effect[i]),
                "t_statistic": float(t[i]),
                "p_value": float(p[i]),
                "q_value": float(q),
                "ci_low": float(lo[i]),
                "ci_high": float(hi[i]),
                "direction_matched": matched,
                "status": "replicated" if matched and q <= plan["fdr"] else "not_replicated",
            }
        )
    return {"family_size": len(locked), "rows": rows, "synthetic": cohort["synthetic"]}
