#!/usr/bin/env python3
"""Frozen, paired Secondary evidence-helper comparison. No retries or hidden grading.

V1/V2 call the real application's helper endpoint. The plain arm calls the same
adapter with exactly the same context and no team system instructions. A new
output directory is required per arm; existing attempts cannot be overwritten.
"""

import argparse
import hashlib
import json
import os
import random
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from genesis_science.helper import REQUEST_LIMITS, instructions, messages, respond, sources
from run_benchmark_pilot import cases

ROOT = Path(__file__).resolve().parents[1]


def write(path, value):
    with path.open("x") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def stamp():
    return datetime.now(UTC).isoformat()


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def load_env():
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if (line.startswith("GENESIS_") or line.startswith("NVIDIA_API_KEY=")) and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    if os.environ.get("NVIDIA_API_KEY") and not os.environ.get("GENESIS_LLM_API_KEY"):
        os.environ["GENESIS_LLM_API_KEY"] = os.environ["NVIDIA_API_KEY"]
    if os.environ.get("NVIDIA_API_KEY"):
        os.environ.setdefault("GENESIS_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
        os.environ.setdefault("GENESIS_LLM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
        os.environ.setdefault("GENESIS_LLM_API", "chat_completions")
        os.environ.setdefault("GENESIS_LLM_STREAM", "true")


def settings():
    """Save the matched transport settings, never credentials or their hashes."""
    return {
        "model": os.environ.get("GENESIS_LLM_MODEL")
        or ("nvidia/nemotron-3-ultra-550b-a55b" if os.environ.get("NVIDIA_API_KEY") else None),
        "provider_base_url": os.environ.get("GENESIS_LLM_BASE_URL")
        or ("https://integrate.api.nvidia.com/v1" if os.environ.get("NVIDIA_API_KEY") else None),
        "api": os.environ.get("GENESIS_LLM_API", "chat_completions"),
        "streaming": os.environ.get(
            "GENESIS_LLM_STREAM", "true" if os.environ.get("NVIDIA_API_KEY") else "false"
        ).lower()
        == "true",
        "chat_tokens": REQUEST_LIMITS["chat_tokens"],
        "response_tokens": REQUEST_LIMITS["response_tokens"],
        "provider_timeout_seconds": REQUEST_LIMITS["timeout_seconds"],
        "concise": REQUEST_LIMITS["concise"],
        "nvidia_temperature": REQUEST_LIMITS["nvidia_temperature"],
        "retries": 0,
    }


def plan(directory):
    directory.mkdir(parents=True, exist_ok=False)
    rows = []
    for case in cases("B"):
        source, question = case["input"].rsplit("\n\n", 1)
        rows.append(
            {"id": case["case_id"], "question": question, "source_text": source, "language": "en"}
        )
    if len(rows) != 15 or len({r["id"] for r in rows}) != 15:
        raise ValueError("The protocol requires exactly 15 distinct cases")
    write(directory / "cases.json", rows)
    files = [
        "benchmark/reviewer/scoring.md",
        "benchmark/cases/yai-tricks.md",
        "benchmark/cases/research-synthesis.md",
        "scripts/run_benchmark_pilot.py",
        "scripts/secondary_compare.py",
        "python/genesis_science/helper.py",
        "python/genesis_science/agents.py",
        "python/genesis_science/cli.py",
        "crates/genesis-api/src/helper.rs",
        "crates/genesis-api/src/main.rs",
        "data/secondary/instructions-v1.txt",
        "data/secondary/instructions-v2.txt",
        "data/secondary/scoring.json",
    ]
    rng = random.Random(20261208)
    order = rng.sample([r["id"] for r in rows], len(rows))
    schedule = [
        {"case_id": identity, "arm": arm}
        for identity in order
        for arm in rng.sample(["v1", "v2", "plain"], 3)
    ]
    write(
        directory / "protocol.json",
        {
            "frozen_at": stamp(),
            "cases_sha256": sha((directory / "cases.json").read_text()),
            "arms": ["v1", "v2", "plain"],
            "attempts_per_case_arm": 1,
            "schedule": schedule,
            "seed": 20261208,
            "provider": settings(),
            "knowledge": [
                {"id": s["id"], "sha256": sha(s["text"]), "path": s["path"]} for s in sources()
            ],
            "instructions": {v: sha(instructions(v)) for v in ("v1", "v2")},
            "source_files": {p: sha((ROOT / p).read_text()) for p in files},
            "grading": (
                "Coding assistant applies saved B predicates plus critical-error checks, including "
                "unsupported CI confidence levels. Not independent or blinded human grading. "
                "Failures remain in the 15-case denominator. No qualification threshold invented."
            ),
            "scope": (
                "Evidence helper only; not the full literature Planner/Worker workflow or "
                "clinical evaluation. Cases and knowledge reuse historical teaching material; "
                "they are not unseen validation data."
            ),
            "fix_plan": (
                "Both instruction versions were prepared before this run. V2 responds to the "
                "historic 7 December pilot's uncertainty/citation issues and the public quest's "
                "identity/handover requirements. No tuning on this new V1 output. "
                "Knowledge notes, model and transport are identical across all arms."
            ),
            "plain_context": (
                "Same question, source packet, language and educational knowledge notes. "
                "No team system/role/vibe/rule message. Provider safety remains enabled. "
                "The shared notes contain domain advice; this baseline removes the system "
                "instructions, not that shared knowledge."
            ),
            "student_review": (
                "Pending; coding-assistant-prepared cases/protocol frozen before this run, "
                "not student-authored questions or outside-team feedback."
            ),
        },
    )
    for version in ("v1", "v2"):
        (directory / f"instructions-{version}.txt").write_text(instructions(version) + "\n")
    write(directory / "knowledge.json", sources())
    write(
        directory / "scoring.json", json.loads((ROOT / "data/secondary/scoring.json").read_text())
    )
    for path in files:
        saved = directory / "frozen_source" / path
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text((ROOT / path).read_text())
    write(
        directory / "freeze-integrity.json",
        {
            "protocol_sha256": sha((directory / "protocol.json").read_text()),
            "scope": "Local integrity snapshot, not a signature or independent preregistration",
        },
    )
    print(directory, flush=True)


def run(directory, arm, url):
    if (
        sha((directory / "protocol.json").read_text())
        != json.loads((directory / "freeze-integrity.json").read_text())["protocol_sha256"]
    ):
        raise ValueError("Frozen protocol changed")
    protocol = json.loads((directory / "protocol.json").read_text())
    if sha((directory / "cases.json").read_text()) != protocol["cases_sha256"]:
        raise ValueError("Frozen cases changed")
    for s in sources():
        if sha(s["text"]) != next(r["sha256"] for r in protocol["knowledge"] if r["id"] == s["id"]):
            raise ValueError("Frozen knowledge changed")
    for path, expected in protocol["source_files"].items():
        if sha((ROOT / path).read_text()) != expected:
            raise ValueError(f"Frozen source changed: {path}")
    if settings() != protocol["provider"]:
        raise ValueError("Frozen provider settings changed")
    selected = protocol["arms"] if arm == "all" else [arm]
    if any(a != "plain" for a in selected):
        with urllib.request.urlopen(url + "/api/helper/config", timeout=10) as response:
            config = json.load(response)
        for version in ("v1", "v2"):
            if config["versions"][version]["sha256"] != protocol["instructions"][version]:
                raise ValueError("App instructions differ from frozen instructions")
        if [{k: s[k] for k in ("id", "sha256", "path")} for s in config["knowledge"]] != (
            protocol["knowledge"]
        ):
            raise ValueError("App knowledge differs from frozen knowledge")
    rows = {r["id"]: r for r in json.loads((directory / "cases.json").read_text())}
    for a in selected:
        out = directory / a
        out.mkdir(exist_ok=False)
        write(
            out / "started.json",
            {
                "started_at": stamp(),
                "arm": a,
                "provider": settings(),
                "url": url if a != "plain" else None,
            },
        )
    for task in protocol["schedule"]:
        identity, current_arm = task["case_id"], task["arm"]
        if current_arm not in selected:
            continue
        out = directory / current_arm
        case = rows[identity]
        payload = {k: v for k, v in case.items() if k != "id"}
        request_messages = messages(payload, current_arm)
        result = {"case_id": identity, "arm": current_arm, "started_at": stamp(), "attempt": 1}
        write(out / f"{identity}.request.json", request_messages)
        try:
            if current_arm == "plain":
                response = respond(payload, "plain")
                result.update(status="completed", response=response)
            else:
                request = urllib.request.Request(
                    url + "/api/helper/answers",
                    json.dumps(payload | {"version": current_arm}).encode(),
                    {"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=70) as response:
                    value = json.load(response)
                result.update(value)
                with urllib.request.urlopen(
                    url + "/api/helper/answers/" + result["id"], timeout=10
                ) as response:
                    persisted = json.load(response)
                if persisted != value:
                    raise ValueError("Persisted app record differs from returned observation")
                result["persistence_verified"] = True
            if result["status"] == "completed":
                response = result["response"]
                if response.get("version") != current_arm:
                    raise ValueError("App served the wrong instruction version")
                expected = sha(json.dumps(request_messages, ensure_ascii=False, sort_keys=True))
                if response["request_sha256"] != expected:
                    raise ValueError("Executed request differs from the frozen context")
                for field in ("model", "provider_base_url", "api", "streaming"):
                    if response["provider"][field] != protocol["provider"][field]:
                        raise ValueError(f"Provider mismatch: {field}")
                (out / f"{identity}.answer.md").write_text(response["answer"] + "\n")
                result["comparison_verified"] = True
        except Exception as error:
            result.update(status="failed", error=str(error)[:500])
        result["finished_at"] = stamp()
        write(out / f"{identity}.result.json", result)
        print(current_arm, identity, result["status"], flush=True)
    for a in selected:
        write(
            directory / a / "finished.json",
            {
                "finished_at": stamp(),
                "attempted": len(rows),
                "automatic_retries": 0,
            },
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["freeze", "run"])
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--arm", choices=["v1", "v2", "plain", "all"])
    parser.add_argument("--url", default="http://127.0.0.1:8788")
    args = parser.parse_args()
    load_env()
    if args.action == "freeze":
        plan(args.directory)
    else:
        if not args.arm:
            parser.error("--arm required")
        run(args.directory, args.arm, args.url)


if __name__ == "__main__":
    main()
