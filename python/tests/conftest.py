import pytest
from genesis_science.data import synthetic_cohort


@pytest.fixture
def plan():
    return {
        "fdr": 0.05,
        "min_effect": 0.5,
        "min_stability": 0.8,
        "bootstrap_iterations": 200,
        "max_candidates": 10,
        "seed": 42,
        "question": "Which synthetic asthma effects replicate?",
        "mode": "offline",
    }


@pytest.fixture
def cohort():
    return synthetic_cohort(42, "discovery")
