import numpy as np
import pytest
from genesis_science.common import GateError
from genesis_science.data import audit, design, synthetic_cohort
from genesis_science.enrichment import enrich, enrichment_score
from genesis_science.statistics import bh, discover, fit, replicate
from scipy.stats import false_discovery_control, ttest_ind


def test_bh_matches_independent_scipy_reference():
    p = np.random.default_rng(8).uniform(size=1000)
    np.testing.assert_allclose(bh(p), false_discovery_control(p), rtol=1e-12)
    assert bh([]).size == 0


@pytest.mark.parametrize("p", [[-0.01], [1.1], [np.nan], [np.inf]])
def test_bh_refuses_invalid_probabilities(p):
    with pytest.raises(GateError):
        bh(p)


def test_two_group_ols_matches_pooled_t_reference():
    rng = np.random.default_rng(4)
    y = rng.normal(size=(60, 3))
    y[30:, :] += [1, -0.5, 0]
    x = np.column_stack([np.ones(60), np.r_[np.zeros(30), np.ones(30)]])
    effects, statistics, p, low, high = fit(x, y)
    expected = ttest_ind(y[30:], y[:30], equal_var=True)
    np.testing.assert_allclose(statistics, expected.statistic, rtol=1e-12)
    np.testing.assert_allclose(p, expected.pvalue, rtol=1e-12)
    np.testing.assert_allclose(effects, y[30:].mean(0) - y[:30].mean(0))
    assert np.all(low <= effects) and np.all(effects <= high)


def test_signal_recovery_covariates_and_reproducibility(cohort, plan):
    result = discover(cohort, plan)
    selected = [r for r in result["rows"] if r["eligible"]]
    assert len(selected) >= 10
    # BH controls an expected error proportion, not zero false positives in every realization.
    locked = sorted(selected, key=lambda r: (-r["score"], r["gene"]))[:10]
    assert sum(r["gene"] in cohort["genes"][:15] for r in locked) / len(locked) >= 0.9
    second = discover(cohort, plan)
    assert result == second
    assert np.linalg.matrix_rank(design(cohort)) == 5


def test_null_is_not_forced_positive(plan):
    result = discover(synthetic_cohort(42, "discovery", "null"), plan)
    assert not any(r["eligible"] for r in result["rows"])


def test_replication_adjusts_whole_locked_family_and_missing_gene(plan):
    h = synthetic_cohort(42, "holdout")
    registry = {
        "candidates": [{"gene": "POSTN", "direction": 1}, {"gene": "ABSENT", "direction": 1}]
    }
    result = replicate(h, registry, plan)
    assert result["family_size"] == 2
    assert result["rows"][0]["status"] == "replicated"
    assert result["rows"][1]["status"] == "inconclusive"
    assert result["rows"][1]["q_value"] == 1
    assert result["rows"][0]["q_value"] == min(2 * result["rows"][0]["p_value"], 1)


def test_reversed_effect_is_not_replication(plan):
    h = synthetic_cohort(42, "holdout", "reversal")
    r = replicate(h, {"candidates": [{"gene": "POSTN", "direction": 1}]}, plan)
    assert r["rows"][0]["status"] == "not_replicated"


def test_exploratory_enrichment_has_correct_sign_and_finite_nes():
    ranked = [(f"G{i}", 10 - i) for i in range(20)]
    assert enrichment_score(ranked, {"G0", "G1", "G2"})[0] > 0
    assert enrichment_score(ranked, {"G17", "G18", "G19"})[0] < 0
    sets = {"version": "test", "sets": {"top": ["G0", "G1", "G2"]}}
    result = enrich([{"gene": g, "t_statistic": t} for g, t in ranked], sets, 42)
    assert np.isfinite(result["rows"][0]["nes"])
    assert 0 < result["rows"][0]["p_value"] <= 1


def test_repeated_participants_are_rejected(cohort):
    cohort["samples"][1]["subject_id"] = cohort["samples"][0]["subject_id"]
    with pytest.raises(GateError, match="baseline"):
        audit(cohort)


def test_fractional_covariate_is_not_silently_truncated(cohort):
    cohort["samples"][0]["sex"] = 0.9
    with pytest.raises(GateError, match="binary"):
        audit(cohort)


def test_holdout_fits_only_present_locked_genes(plan):
    cohort = synthetic_cohort(42, "holdout")
    gene = cohort["genes"][3]
    registry = {"candidates": [{"gene": gene, "direction": 1}]}
    expected = replicate(cohort, registry, plan)
    for row in cohort["expression"]:
        row[0] = 0.0
    assert replicate(cohort, registry, plan) == expected
    registry["candidates"][0]["gene"] = "ABSENT"
    missing = replicate(cohort, registry, plan)["rows"][0]
    assert missing["status"] == "inconclusive"
    assert missing["q_value"] == 1
    registry["candidates"][0]["gene"] = cohort["genes"][0]
    with pytest.raises(GateError, match="residual variance"):
        replicate(cohort, registry, plan)
