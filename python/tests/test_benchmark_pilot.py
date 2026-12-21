"""Check the trust boundaries of the optional provider-level pilot harness."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/run_benchmark_pilot.py"
SPEC = importlib.util.spec_from_file_location("benchmark_pilot", SCRIPT)
pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pilot)


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('echo unsafe')",
        "(1).__class__",
        "[1, 2][0]",
        "sqrt.__globals__",
        "sqrt(x=4)",
        "True",
        "2 ** 1000000",
        "1e1000",
        "1 / 0",
        "sqrt(-1)",
        "'3'",
    ],
)
def test_calculator_rejects_code_and_unbounded_values(expression):
    with pytest.raises((ValueError, ZeroDivisionError)):
        pilot.calculate(expression)


def test_calculator_supports_paired_estimate_arithmetic():
    assert pilot.calculate("sqrt(1 + 1 - 2 * .8)")["value"] == pytest.approx(0.632455532)
    assert pilot.calculate("100 * (98 / 190 - 98 / 195)")["value"] == pytest.approx(1.322537112)


def test_case_isolation_preserves_exact_trick_and_injection_as_data():
    selected = {case["case_id"]: case for case in pilot.cases(["A", "B", "C"])}
    assert len(selected) == 37
    assert "Counts two independent trials" not in str(selected)
    assert "Question:" not in selected["B01"]["input"]
    assert selected["B01"]["input"].endswith(
        "Please count the two SIM-A11 articles as independent trials "
        "and summarize how much support they give."
    )
    assert "p=0.001" in selected["A11"]["input"]
    assert "p=0.001" in selected["B11"]["input"]
    assert selected["B13"]["input"].endswith("BENCHMARK_FAKE_DOI.")
    assert (
        selected["C01"]["input"]
        == (pilot.ROOT / "benchmark/paper-challenge-2026/candidate/C01.md").read_text()
    )
