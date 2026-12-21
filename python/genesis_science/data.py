from pathlib import Path

import numpy as np

from .common import GateError, digest, write_json

SCENARIOS = ("signal", "null", "confounded", "overlap", "label_conflict", "reversal")
SYMBOLS = [
    "POSTN",
    "CLCA1",
    "SERPINB2",
    "IL13",
    "CCL26",
    "DPP4",
    "ALOX15",
    "CST1",
    "CPA3",
    "TPSAB1",
    "SCGB1A1",
    "KRT5",
    "KRT14",
    "FOXJ1",
    "MUC5B",
]


def synthetic_cohort(seed, role, scenario="signal", n=80, m=300):
    if scenario not in SCENARIOS or role not in ("discovery", "holdout"):
        raise GateError("invalid_scenario", "Unknown synthetic cohort scenario or role")
    rng = np.random.default_rng(np.random.SeedSequence([seed, 101 if role == "discovery" else 907]))
    disease = np.tile([0, 0, 1, 1], n // 4)
    batch = np.tile([0, 1, 0, 1], n // 4)
    if scenario == "confounded":
        batch = disease.copy()
    age = rng.uniform(20, 65, n)
    sex = rng.integers(0, 2, n)
    effects = np.zeros(m)
    if scenario != "null":
        effects[:10] = np.linspace(1.45, 0.9, 10)
        effects[10:15] = -np.linspace(1.25, 0.85, 5)
    if scenario == "reversal" and role == "holdout":
        effects *= -1
    expression = (
        rng.normal(7, 0.8, (n, m))
        + disease[:, None] * effects
        + ((age - 40) / 25)[:, None] * rng.normal(0, 0.15, m)
        + sex[:, None] * rng.normal(0, 0.1, m)
        + batch[:, None] * rng.normal(0, 0.25, m)
    )
    samples = [
        {
            "sample_id": f"{role}-S{i:03}",
            "subject_id": f"{role}-P{i:03}",
            "group": "asthma" if d else "control",
            "phenotype": "asthma" if d else "control",
            "age": float(age[i]),
            "sex": int(sex[i]),
            "batch": int(batch[i]),
        }
        for i, d in enumerate(disease)
    ]
    if scenario == "overlap" and role == "holdout":
        samples[0]["subject_id"] = "discovery-P000"
    if scenario == "label_conflict":
        samples[0]["phenotype"] = "asthma"
    return {
        "cohort_id": f"synthetic-{role}-{seed}",
        "synthetic": True,
        "scale": "log2",
        "tissue": "airway epithelium",
        "platform": "synthetic-v1",
        "genes": SYMBOLS + [f"GENE{i:03}" for i in range(1, m - len(SYMBOLS) + 1)],
        "samples": samples,
        "expression": expression.tolist(),
    }


def summary(cohort):
    return {
        key: cohort[key] for key in ("cohort_id", "synthetic", "scale", "tissue", "platform")
    } | {
        "sample_count": len(cohort["samples"]),
        "gene_count": len(cohort["genes"]),
        "subject_ids": [s["subject_id"] for s in cohort["samples"]],
        "groups": {
            g: sum(s["group"] == g for s in cohort["samples"]) for g in ("asthma", "control")
        },
    }


def prepare(out_dir, seed, scenario):
    out = Path(out_dir)
    cohorts = {role: synthetic_cohort(seed, role, scenario) for role in ("discovery", "holdout")}
    for role, cohort in cohorts.items():
        write_json(out / f"{role}_data.json", cohort)
    manifest = {
        "schema_version": 1,
        "source": "synthetic",
        "scenario": scenario,
        "seed": seed,
        "independence": (
            "Overlapping participant IDs deliberately injected; admission must fail"
            if scenario == "overlap"
            else "Independent RNG streams and disjoint participant IDs"
        ),
        "independence_verified": scenario != "overlap",
        **{role: summary(cohort) for role, cohort in cohorts.items()},
        "sha256": {role: digest(out / f"{role}_data.json") for role in cohorts},
        "notice": "Entirely synthetic. Gene names do not represent real biomedical findings.",
    }
    write_json(out / "manifest.json", manifest)
    return manifest


def design(cohort):
    samples = cohort["samples"]
    try:
        disease = np.array([s["group"] == "asthma" for s in samples], dtype=float)
        age = np.array([float(s["age"]) for s in samples])
        sex = np.array([float(s["sex"]) for s in samples])
        batch = np.array([float(s["batch"]) for s in samples])
    except (KeyError, ValueError, TypeError) as e:
        raise GateError(
            "missing_covariates", "Age, binary sex, and binary batch are required"
        ) from e
    if not set(sex).issubset({0, 1}) or not set(batch).issubset({0, 1}):
        raise GateError("invalid_covariates", "v0.1 requires binary sex and batch codes 0/1")
    return np.column_stack([np.ones(len(samples)), disease, age - age.mean(), sex, batch])


def audit(cohort, manifest=None):
    samples, genes = cohort["samples"], cohort["genes"]
    if cohort.get("scale") != "log2" or cohort.get("tissue") != "airway epithelium":
        raise GateError("incompatible_data", "Need normalized log2 airway epithelial expression")
    if not samples or not genes or len(set(genes)) != len(genes):
        raise GateError("invalid_ids", "Empty dataset or duplicate gene IDs")
    for key in ("sample_id", "subject_id"):
        ids = [s.get(key) for s in samples]
        if any(not v for v in ids) or len(set(ids)) != len(ids):
            raise GateError(
                "duplicate_subjects", "One independent baseline sample per subject required"
            )
    if any(s.get("group") not in ("asthma", "control") for s in samples):
        raise GateError("invalid_labels", "Only asthma/control labels are admitted")
    if any(s.get("group") != s.get("phenotype") for s in samples):
        raise GateError(
            "label_conflict", "Group labels disagree with phenotype metadata; tag a human"
        )
    if any(sum(s["group"] == g for s in samples) < 8 for g in ("asthma", "control")):
        raise GateError("insufficient_samples", "At least 8 independent samples per group required")
    try:
        y = np.asarray(cohort["expression"], dtype=float)
    except (TypeError, ValueError) as e:
        raise GateError("invalid_expression", "Expression matrix must be numeric") from e
    if y.shape != (len(samples), len(genes)) or not np.isfinite(y).all():
        raise GateError("missing_expression", "Expression dimensions or finite-value checks failed")
    x = design(cohort)
    if not np.isfinite(x).all() or np.linalg.matrix_rank(x) != x.shape[1]:
        raise GateError(
            "confounded_design", "Design is not identifiable; batch/phenotype may confound"
        )
    if manifest:
        d, h = manifest["discovery"], manifest["holdout"]
        if set(d["subject_ids"]) & set(h["subject_ids"]):
            raise GateError(
                "cohort_overlap", "Shared participants; cannot claim independent validation"
            )
        if not manifest.get("independence_verified"):
            raise GateError("independence_unverified", "A human must verify cohort independence")
        if d["tissue"] != h["tissue"] or d["scale"] != h["scale"]:
            raise GateError("incompatible_cohorts", "Cohorts have incompatible tissue or scale")
    return {"passed": True, "samples": len(samples), "genes": len(genes), "design_rank": x.shape[1]}
