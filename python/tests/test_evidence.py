import pytest
from genesis_science.common import GateError, write_json
from genesis_science.replay import compare_rows, verify_inventory


def test_bundle_cannot_read_outside_its_directory(tmp_path):
    with pytest.raises(GateError, match="plain filenames"):
        verify_inventory(tmp_path, {"../secret.json": "x"})


def test_changed_artifact_is_rejected(tmp_path):
    write_json(tmp_path / "result.json", {"effect": 4})
    with pytest.raises(GateError, match="changed"):
        verify_inventory(tmp_path, {"result.json": "not-the-frozen-hash"})


def test_replay_checks_missing_values_and_claims():
    original = [{"gene": "A", "effect": None, "status": "inconclusive"}]
    compare_rows(original, original, ("effect", "status"))
    fabricated = [{"gene": "A", "effect": 1, "status": "replicated"}]
    with pytest.raises(GateError):
        compare_rows(original, fabricated, ("effect", "status"))
