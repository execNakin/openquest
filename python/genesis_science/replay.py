"""Audit exported evidence without reopening an orchestrator's holdout permit."""

import hashlib
import json
from pathlib import Path

import numpy as np

from .common import GateError, check_digest, read_json
from .statistics import discover, replicate


def verify_inventory(root, inventory):
    for name, expected in inventory.items():
        if Path(name).name != name or name in (".", ".."):
            raise GateError("unsafe_bundle", "Inventory filenames must be plain filenames")
        check_digest(root / name, expected)


def compare_rows(actual, saved, fields):
    if len(actual) != len(saved):
        raise GateError("reproduction_mismatch", "Result family size differs")
    for a, b in zip(actual, saved, strict=True):
        if a["gene"] != b["gene"]:
            raise GateError("reproduction_mismatch", "Gene order differs")
        for key in fields:
            left, right = a.get(key), b.get(key)
            if isinstance(left, bool) or not isinstance(left, (int, float)):
                equal = left == right
            else:
                equal = isinstance(right, (int, float)) and np.isclose(
                    left, right, rtol=1e-8, atol=1e-12
                )
            if not equal:
                raise GateError("reproduction_mismatch", f"Result changed: {a['gene']} {key}")


def replay(directory):
    if (Path(directory) / "investigation.json").is_file():
        from .investigation_replay import replay as research_replay

        return research_replay(directory)
    root = Path(directory).resolve()
    inventory = read_json(root / "checksums.json")
    if not {"run.json", "plan.json", "events.json", "report.md"}.issubset(inventory):
        raise GateError("incomplete_bundle", "Required evidence is missing from the inventory")
    verify_inventory(root, inventory)
    events = read_json(root / "events.json")
    previous = "GENESIS"
    for seq, event in enumerate(events):
        raw = event["canonical_payload"]
        canonical = json.loads(raw)
        sha = hashlib.sha256(raw.encode()).hexdigest()
        visible = {k: v for k, v in event.items() if k not in ("hash", "canonical_payload")}
        if (
            sha != event["hash"]
            or canonical != visible
            or canonical["seq"] != seq
            or canonical["previous_hash"] != previous
        ):
            raise GateError("audit_chain", "Audit event chain was changed")
        previous = sha
    plan = read_json(root / "plan.json")
    run = read_json(root / "run.json")
    check_digest(root / "plan.json", run["plan_sha256"])
    expected_seal = (run.get("result") or {}).get("sealed_manifest_sha256")
    if expected_seal:
        check_digest(root / "sealed_artifacts.json", expected_seal)
        sealed = read_json(root / "sealed_artifacts.json")
        if not set(sealed).issubset(inventory):
            raise GateError("incomplete_bundle", "Sealed evidence is missing from the bundle")
        verify_inventory(root, sealed)
    if run["status"] != "completed":
        if run["plan"].get("execution") == "planner_workers_v1" and run.get("result"):
            if not events or events[-1]["details"] != run["result"]:
                raise GateError("audit_chain", "Final event and stored outcome disagree")
        return {
            "verified": True,
            "status": run["status"],
            "recomputed": False,
            "reason": "Stopped/failed/blocked run; no successful findings claimed",
        }
    if not expected_seal:
        raise GateError("incomplete_bundle", "Completed run is missing its evidence seal")
    if not events or events[-1]["details"] != run["result"]:
        raise GateError("audit_chain", "Final event and stored outcome disagree")
    manifest = read_json(root / "manifest.json")
    for role in ("discovery", "holdout"):
        check_digest(root / f"{role}_data.json", manifest["sha256"][role])
    discovery = discover(read_json(root / "discovery_data.json"), plan, manifest)
    original = read_json(root / "discovery.json")
    compare_rows(
        discovery["rows"],
        original["rows"],
        (
            "effect",
            "t_statistic",
            "p_value",
            "q_value",
            "ci_low",
            "ci_high",
            "stability",
            "eligible",
            "score",
        ),
    )
    registry = read_json(root / "registry.json")
    check_digest(root / "registry.json", run["registry_sha256"])
    check_digest(root / "discovery.json", registry["discovery_sha256"])
    if registry["candidates"]:
        new = replicate(read_json(root / "holdout_data.json"), registry, plan)
        saved = read_json(root / "replication.json")
        compare_rows(
            new["rows"],
            saved["rows"],
            (
                "effect",
                "t_statistic",
                "p_value",
                "q_value",
                "ci_low",
                "ci_high",
                "status",
                "direction_matched",
                "reason",
            ),
        )
    else:
        saved = read_json(root / "replication.json")
        if not saved.get("skipped") or run["holdout_used"]:
            raise GateError("reproduction_mismatch", "Null discovery must leave holdout unused")
    return {
        "verified": True,
        "recomputed": True,
        "discovery_genes": len(discovery["rows"]),
        "locked_candidates": len(registry["candidates"]),
        "audit_events": len(events),
        "note": "Audit reproduction only; not another independent validation experiment",
    }
