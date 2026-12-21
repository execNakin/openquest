#!/usr/bin/env python3
"""Exercise the real configured localhost agent loop and preserve observed evidence."""

import argparse
import hashlib
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from genesis_science.replay import replay

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    parser.add_argument("--seed", type=int, default=20261208)
    args = parser.parse_args()
    evidence = {
        "at": datetime.now(UTC).isoformat(),
        "passed": False,
        "provider": "real configured localhost model",
        "synthetic_data": True,
    }

    def request(path, body=None, status=200):
        req = urllib.request.Request(
            args.url + path,
            data=json.dumps(body, ensure_ascii=False).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                raw, actual = response.read(), response.status
        except urllib.error.HTTPError as error:
            raw, actual = error.read(), error.code
        assert actual == status, (path, actual, raw[:1000])
        return raw if path.endswith(("/bundle", "/report")) else json.loads(raw)

    try:
        system = request("/api/system")
        assert system["llm_model"] == "gpt-6.1-sol" and system["llm_api"] == "responses", system
        run = request(
            "/api/runs",
            {
                "question": (
                    "Which synthetic asthma effects replicate under the frozen OLS protocol?"
                ),
                "seed": args.seed,
                "scenario": "signal",
                "mode": "live",
            },
            201,
        )["run"]
        run_id = run["id"]
        path = "/api/runs/" + run_id
        evidence["run_id"] = run_id
        (ROOT / "runtime/agent-live-session.json").write_text(json.dumps({"run_id": run_id}) + "\n")
        request(path + "/approve", {"plan_sha256": run["plan_sha256"]}, 202)
        question = request(
            path + "/messages",
            {
                "kind": "question",
                "text": "ตอนนี้ทำอะไรไปแล้วบ้าง และอะไรยังต้องตรวจ? อ้างอิงหลักฐานที่มีใน snapshot นี้",
            },
            202,
        )
        steering = request(
            path + "/messages",
            {
                "kind": "steer",
                "text": (
                    "When reviewing evidence, explicitly distinguish synthetic software checks "
                    "from real asthma findings. Keep the frozen methods and holdout rules."
                ),
            },
            202,
        )
        print("Started real localhost agent loop: " + run_id, flush=True)
        print("Concurrent question and planner direction accepted.", flush=True)
        observed_question_while_running = False
        deadline = time.monotonic() + 1020
        last_stage = None
        while time.monotonic() < deadline:
            detail = request(path)
            messages = {m["id"]: m for m in detail["messages"]}
            if (
                messages[question["id"]]["status"] == "answered"
                and detail["run"]["status"] == "running"
            ):
                observed_question_while_running = True
            agent = detail.get("agent") or {}
            stage = (
                detail["run"]["status"],
                agent.get("provider_calls"),
                [(w["kind"], w["status"]) for w in agent.get("workers", [])],
            )
            if stage != last_stage:
                print(
                    json.dumps({"status": stage[0], "calls": stage[1], "workers": stage[2]}),
                    flush=True,
                )
                last_stage = stage
            if detail["run"]["status"] != "running" and messages[question["id"]]["status"] not in (
                "queued",
                "answering",
            ):
                break
            time.sleep(0.5)
        else:
            raise AssertionError(
                "Real live loop did not reach a terminal state within its bounded budget"
            )

        evidence["run"] = detail["run"]
        evidence["messages_during_run"] = detail["messages"]
        evidence["question_answered_while_running"] = observed_question_while_running
        assert detail["run"]["status"] == "completed", detail["run"]
        assert detail["run"]["result"]["verified"] and detail["run"]["holdout_used"]
        assert observed_question_while_running, (
            "Question must finish independently while science runs"
        )
        assert messages[steering["id"]]["status"] == "delivered", messages
        directory = ROOT / "runtime/runs" / run_id
        sealed_bytes = (directory / "sealed_artifacts.json").read_bytes()
        seal_sha = hashlib.sha256(sealed_bytes).hexdigest()
        event_bytes = json.dumps(detail["events"], sort_keys=True).encode()
        followup = request(
            path + "/messages",
            {
                "kind": "question",
                "text": ("สรุปผลสังเคราะห์ที่ตรวจเสร็จแล้ว ข้อจำกัด และการใช้ holdout จากหลักฐานที่มี"),
            },
            202,
        )
        deadline = time.monotonic() + 190
        while time.monotonic() < deadline:
            detail = request(path)
            answer = next(m for m in detail["messages"] if m["id"] == followup["id"])
            if answer["status"] not in ("queued", "answering"):
                break
            time.sleep(0.5)
        assert answer["status"] == "answered", answer
        assert (directory / "sealed_artifacts.json").read_bytes() == sealed_bytes
        assert json.dumps(detail["events"], sort_keys=True).encode() == event_bytes
        assert detail["run"]["result"]["sealed_manifest_sha256"] == seal_sha
        evidence["question_after_completion"] = answer
        evidence["later_chat_preserved_scientific_seal_and_events"] = True

        archive = request(path + "/bundle")
        output = ROOT / "runtime/agent-live-export" / run_id
        output.mkdir(parents=True, exist_ok=True)
        (output.parent / (run_id + ".zip")).write_bytes(archive)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            bundle.extractall(output)
        reproduction = replay(output)
        evidence["replay"] = reproduction
        trace = json.loads((output / "agent_trace.json").read_text())
        turns = trace["turns"]
        assert len(turns) == trace["provider_calls"] == detail["agent"]["provider_calls"]
        reported = sum((t["response"].get("provider") or {}).get("tokens") or 0 for t in turns)
        assert reported == trace["reported_tokens"] == detail["agent"]["provider_tokens"]
        assert all(t["response"] is not None and t["observation"] is not None for t in turns)
        providers = [t["response"]["provider"] for t in turns if t["response"].get("provider")]
        assert providers and all(
            p["endpoint"] == "http://127.0.0.1:8000/v1/responses"
            and p["model"] == "gpt-6.1-sol"
            and p["streaming"]
            for p in providers
        )
        assert any(t["request"]["steering_messages"] for t in turns if t["role"] == "planner")
        assert len(detail["agent"]["workers"]) == 5
        assert all(w["status"] == "completed" for w in detail["agent"]["workers"])
        assert (
            sum(
                e["details"].get("holdout_used") is True
                for e in detail["events"]
                if e["stage"] == "replicate"
            )
            == 1
        )
        assert any(t["request"]["session_history"] for t in turns if t["role"] == "worker")
        evidence["trace_summary"] = {
            "provider_calls": len(turns),
            "reported_tokens": reported,
            "unreported_usage_calls": trace["unreported_usage_calls"],
            "response_models": sorted({p.get("response_model") or "unreported" for p in providers}),
            "selected_tools": [
                {
                    "session": t["session_id"],
                    "round": t["round"],
                    "tool": (t["response"].get("decision") or {}).get("tool"),
                    "rejection": t.get("rejection"),
                }
                for t in turns
            ],
        }
        evidence["passed"] = True
        evidence["limits"] = [
            "One genuine live run is functional evidence, not a controlled agent comparison.",
            "All scientific cohorts are synthetic; no real asthma or clinical claim follows.",
        ]
        print(
            "PASS real localhost agent loop, concurrent chat, steering, seal and replay", flush=True
        )
    except Exception as error:
        evidence["failure"] = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        run_id = evidence.get("run_id", "preflight-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S"))
        destination = ROOT / "docs/evidence" / f"agent-loop-localhost-{run_id}.json"
        destination.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
        print("Evidence written to " + str(destination), flush=True)


if __name__ == "__main__":
    main()
