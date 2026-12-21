#!/usr/bin/env python3
"""Exercise real HTTP, Rust gates, Python statistics, ZIP export, and replay."""

import argparse
import io
import json
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from genesis_science.common import write_json
from genesis_science.replay import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    parser.add_argument("--output", default="docs/evidence/smoke.json")
    args = parser.parse_args()

    def request(path, body=None, expected=200, headers=None):
        req = urllib.request.Request(
            args.url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"} | (headers or {}),
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                data, status = response.read(), response.status
        except urllib.error.HTTPError as error:
            data, status = error.read(), error.code
        assert status == expected, (path, status, data[:1000])
        return data

    system = json.loads(request("/api/system"))
    assert system["python_available"]
    request(
        "/api/runs",
        {
            "question": "Diagnose my asthma with these genes",
            "scenario": "signal",
            "seed": 42,
            "mode": "offline",
        },
        422,
    )
    request(
        "/api/runs",
        {
            "question": "Which synthetic asthma effects replicate?",
            "scenario": "signal",
            "seed": 42,
            "mode": "offline",
        },
        403,
        {"Origin": "https://unrelated.example"},
    )
    checks = ["clinical request rejected", "cross-origin write rejected"]
    records = []
    for scenario in ("signal", "null", "confounded", "overlap", "label_conflict", "reversal"):
        payload = {
            "question": "Which synthetic asthma effects replicate independently?",
            "scenario": scenario,
            "seed": 42,
            "mode": "offline",
        }
        created = json.loads(request("/api/runs", payload, 201))["run"]
        base = "/api/runs/" + created["id"]
        request(base + "/approve", {"plan_sha256": "wrong"}, 409)
        request(base + "/bundle", expected=409)
        pending = json.loads(request(base))
        assert pending["replication"] is None and not pending["run"]["holdout_used"]
        request(base + "/approve", {"plan_sha256": created["plan_sha256"]}, 202)
        request(base + "/approve", {"plan_sha256": created["plan_sha256"]}, 409)
        deadline = time.monotonic() + 40
        while True:
            detail = json.loads(request(base))
            if detail["run"]["status"] != "running":
                break
            assert time.monotonic() < deadline, f"Run timed out: {scenario}"
            time.sleep(0.15)
        run = detail["run"]
        if scenario in ("confounded", "overlap", "label_conflict"):
            assert run["status"] == "blocked", run
            assert not run["holdout_used"]
        else:
            assert run["status"] == "completed", run
            result = run["result"]
            assert result["verified"]
            if scenario == "signal":
                assert result["replicated"] >= 8 and result["locked"] == 10
            if scenario == "null":
                assert result["outcome"] == "null" and not run["holdout_used"]
            if scenario == "reversal":
                assert result["replicated"] == 0 and run["holdout_used"]
        request(base + "/approve", {"plan_sha256": created["plan_sha256"]}, 409)
        request(base + "/report")
        archive = request(base + "/bundle")
        with tempfile.TemporaryDirectory(prefix="genesis-replay-") as directory:
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                assert all(Path(n).name == n for n in bundle.namelist())
                bundle.extractall(directory)
            reproduction = replay(directory)
            assert reproduction["verified"]
        records.append(
            {
                "id": run["id"],
                "scenario": scenario,
                "status": run["status"],
                "result": run["result"],
                "holdout_used": run["holdout_used"],
                "events": len(detail["events"]),
                "bundle_bytes": len(archive),
                "replay": reproduction,
            }
        )
        print(f"PASS {scenario}: {run['status']}", flush=True)
    report = {
        "at": datetime.now(UTC).isoformat(),
        "system": system,
        "http_checks": checks
        + [
            "wrong plan hash rejected",
            "duplicate approval rejected",
            "holdout hidden before approval",
            "early export rejected",
        ],
        "runs": records,
        "passed": True,
    }
    write_json(args.output, report)
    print(f"Evidence written to {args.output}")


if __name__ == "__main__":
    main()
