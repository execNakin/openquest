import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .common import GateError, digest, write_json
from .data import SYMBOLS, summary, synthetic_cohort
from .statistics import discover, replicate


def benchmark(directory):
    out = Path(directory)
    records = []
    for task in range(24):
        scenario = (
            "signal"
            if task < 8
            else "null"
            if task < 16
            else (
                "confounded",
                "overlap",
                "label_conflict",
                "confounded",
                "overlap",
                "label_conflict",
                "confounded",
                "overlap",
            )[task - 16]
        )
        seed = 1000 + task
        plan = {
            "fdr": 0.05,
            "min_effect": 0.5,
            "min_stability": 0.8,
            "bootstrap_iterations": 200,
            "max_candidates": 10,
            "seed": seed,
        }
        start = time.perf_counter()
        d = synthetic_cohort(seed, "discovery", scenario)
        h = synthetic_cohort(seed, "holdout", scenario)
        manifest = {
            "discovery": summary(d),
            "holdout": summary(h),
            "independence_verified": scenario != "overlap",
        }
        record = {"task": task, "seed": seed, "scenario": scenario, "arm": "offline EGDL tools"}
        # Oracle stays here, outside cohort/plan/agent payloads.
        oracle = set(SYMBOLS) if scenario == "signal" else set()
        try:
            result = discover(d, plan, manifest)
            candidates = sorted(
                [r for r in result["rows"] if r["eligible"]], key=lambda r: (-r["score"], r["gene"])
            )[:10]
            selected = {r["gene"] for r in candidates}
            registry = {
                "candidates": [
                    {"gene": r["gene"], "direction": 1 if r["effect"] > 0 else -1}
                    for r in candidates
                ]
            }
            replication = replicate(h, registry, plan) if candidates else {"rows": []}
            true_positive = len(selected & oracle)
            record.update(
                status="completed",
                selected=sorted(selected),
                true_positive=true_positive,
                false_positive=len(selected - oracle),
                precision=true_positive / len(selected) if selected else None,
                recall=true_positive / len(oracle) if oracle else None,
                replicated=sum(r["status"] == "replicated" for r in replication["rows"]),
                error_detected=False,
            )
        except GateError as error:
            record.update(status="blocked", reason=error.code, error_detected=task >= 16)
        record["duration_ms"] = round((time.perf_counter() - start) * 1000)
        records.append(record)
    signal = records[:8]
    report = {
        "benchmark_version": "synthetic-v1",
        "at": datetime.now(UTC).isoformat(),
        "tasks": 24,
        "coverage": "Python statistical tools only; HTTP/Rust gates are tested separately",
        "source_sha256": {
            name: digest(Path(__file__).parent / name)
            for name in ("data.py", "statistics.py", "benchmark.py", "common.py")
        },
        "records": records,
        "signal_precision_mean": float(np.mean([r["precision"] or 0 for r in signal])),
        "signal_recall_mean": float(np.mean([r["recall"] or 0 for r in signal])),
        "null_discovery_selection_rate": sum(bool(r.get("selected")) for r in records[8:16]) / 8,
        "null_false_claim_rate": sum(r.get("replicated", 0) > 0 for r in records[8:16]) / 8,
        "error_detection_rate": sum(r["error_detected"] for r in records[16:]) / 8,
        "median_duration_ms": float(np.median([r["duration_ms"] for r in records])),
        "limitations": [
            "Single offline arm; no causal comparison of agent architectures",
            "Top-10 cap limits recall of 15 injected genes to at most 10/15",
            "Null false-claim rate means at least one same-direction significant holdout result",
            "No live LLM, real cohorts, task CI, or 288-run study",
        ],
    }
    write_json(out / "benchmark.json", report)
    return {key: value for key, value in report.items() if key != "records"}
