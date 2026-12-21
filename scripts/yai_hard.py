"""Freeze the synthetic Secondary suite, then use the existing paired runner."""

import argparse
import csv
import json
import random
from pathlib import Path

from genesis_science.helper import instructions, messages, sources
from secondary_compare import ROOT, load_env, run, settings, sha, stamp, write

SUITE = ROOT / "benchmark/yai-secondary-hard"
ARMS = ["plain", "v1", "v2"]


def read(path):
    return json.loads(path.read_text())


def validate():
    rows = read(SUITE / "boss.json") + read(SUITE / "stretch.json")
    keys = read(SUITE / "reviewer.json")
    ids = [f"{prefix}{n:02}" for prefix in "BX" for n in range(1, 16)]
    with (SUITE / "scoreboard.csv").open() as handle:
        scores = list(csv.DictReader(handle))
    for records in (rows, keys, scores):
        if [r["id"] for r in records] != ids:
            raise ValueError("Expected B01–B15 then X01–X15")
    for row, key in zip(rows, keys, strict=True):
        if not key["must_a"] or not key["must_b"]:
            raise ValueError(row["id"])
        payload = {k: v for k, v in row.items() if k != "id"}
        requests = [messages(payload, arm) for arm in ARMS]
        if len(requests[0]) != 1 or any(req[-1] != requests[0][0] for req in requests):
            raise ValueError("Unmatched context")
        if set(json.loads(requests[0][0]["content"])) != {
            "question",
            "language",
            "knowledge_sources",
            "source_text",
        }:
            raise ValueError("Unexpected model input")
    return rows


def freeze(directory, rows):
    directory.mkdir(parents=True, exist_ok=False)
    write(directory / "cases.json", rows)
    write(directory / "knowledge.json", sources())
    for version in ("v1", "v2"):
        (directory / f"instructions-{version}.txt").write_text(instructions(version) + "\n")
    files = [
        "scripts/yai_hard.py",
        "scripts/secondary_compare.py",
        "scripts/run_benchmark_pilot.py",
        "python/genesis_science/helper.py",
        "python/genesis_science/agents.py",
        "python/genesis_science/cli.py",
        "crates/genesis-api/src/helper.rs",
        "crates/genesis-api/src/investigation_model.rs",
        "crates/genesis-api/src/main.rs",
        "data/secondary/instructions-v1.txt",
        "data/secondary/instructions-v2.txt",
    ]
    files.extend(str(p.relative_to(ROOT)) for p in sorted(SUITE.iterdir()) if p.is_file())
    hashes = {}
    for name in files:
        text = (ROOT / name).read_text()
        hashes[name] = sha(text)
        target = directory / "frozen_source" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    rng = random.Random(20261215)
    schedule = [
        {"case_id": row["id"], "arm": arm}
        for row in rng.sample(rows, len(rows))
        for arm in rng.sample(ARMS, len(ARMS))
    ]
    write(
        directory / "protocol.json",
        {
            "suite": "yai-secondary-hard",
            "frozen_at": stamp(),
            "arms": ARMS,
            "cases_sha256": sha((directory / "cases.json").read_text()),
            "schedule": schedule,
            "seed": 20261215,
            "attempts_per_case_arm": 1,
            "provider": settings(),
            "source_files": hashes,
            "instructions": {v: sha(instructions(v)) for v in ("v1", "v2")},
            "knowledge": [
                {"id": s["id"], "sha256": sha(s["text"]), "path": s["path"]} for s in sources()
            ],
        },
    )
    write(
        directory / "freeze-integrity.json",
        {"protocol_sha256": sha((directory / "protocol.json").read_text())},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "freeze", "run"])
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--arm", choices=ARMS + ["all"], default="all")
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    args = parser.parse_args()
    rows = validate()
    if args.action == "check":
        print("30 synthetic cases, 30 keys, 90 matched request layouts. No model calls.")
        return
    if not args.directory:
        parser.error("--directory is required for freeze and run")
    if (ROOT / ".env").is_file():
        load_env()
    if args.action == "freeze":
        freeze(args.directory, rows)
    else:
        if read(args.directory / "protocol.json").get("suite") != "yai-secondary-hard":
            parser.error("Wrong suite")
        run(args.directory, args.arm, args.url)


if __name__ == "__main__":
    main()
