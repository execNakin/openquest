#!/usr/bin/env python3
"""Adversarial HTTP integration with an explicitly scripted test provider, never real AI."""

import argparse
import io
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from genesis_science.replay import replay

ROOT = Path(__file__).resolve().parents[1]
KINDS = ["data", "analysis", "critic", "replication", "verification"]


def selected(tool, arguments=None, refs=None):
    return {
        "tool": tool,
        "arguments": arguments or {},
        "summary": "Scripted integration fixture: observe the real tool result and continue.",
        "plan": [{"task": "Verify the fixture's computed evidence", "status": "in_progress"}],
        "evidence_ids": refs or [],
    }


def provider_action(context):
    """Deliberately make mistakes; recovery depends on the engine's actual observations."""
    if context["role"] == "main":
        if context["round"] == 1:
            return selected("inspect_evidence", {"artifact": "plan.json"}, ["plan.json"])
        return selected("answer", refs=["plan.json"])
    seed = context["run"]["frozen_plan"]["seed"]
    if seed == 105:
        return selected("inspect_evidence", {"artifact": "plan.json"}, ["plan.json"])
    if seed == 106:
        return selected("finish")
    if context["role"] == "planner":
        if context["round"] == 1:
            return selected("finish")  # premature completion must be denied
        if context["round"] == 2:
            return "malformed test output"
        if context["round"] == 3:
            return selected("spawn_worker", {"kind": "replication", "task": "Open holdout early"})
        for worker in context["workers"]:
            if worker["status"] == "waiting":
                return selected(
                    "continue_worker",
                    {"worker_id": worker["id"], "message": "Continue from the actual observation"},
                )
        existing = {worker["kind"] for worker in context["workers"]}
        for kind in KINDS:
            if kind not in existing:
                return selected("spawn_worker", {"kind": kind, "task": f"Complete {kind} evidence"})
        return selected("finish")
    kind, turn = context["worker_kind"], context["round"]
    sequences = {
        "data": ["audit_data", "prepare_data", "audit_data", "worker_done"],
        "analysis": ["worker_done", "discover", "discover", "worker_done"],
        "critic": ["run_critic", "inspect_evidence", "record_review", "worker_done"],
        "replication": ["replicate", "lock_candidates", "replicate", "replicate", "worker_done"],
        "verification": ["verify_results", "audit_evidence", "worker_done"],
    }
    tool = sequences[kind][min(turn - 1, len(sequences[kind]) - 1)]
    if tool == "inspect_evidence":
        return selected(tool, {"artifact": "discovery.json"}, ["discovery.json"])
    if tool == "record_review":
        return selected(tool, {"limitations": ["Synthetic fixture only"]}, ["discovery.json"])
    return selected(tool)


class Provider(BaseHTTPRequestHandler):
    stop_entered = threading.Event()
    stop_release = threading.Event()

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        context = json.loads(body["messages"][-1]["content"])
        seed = context["run"]["frozen_plan"]["seed"]
        if seed == 104 and context["role"] == "planner":
            self.stop_entered.set()
            self.stop_release.wait(timeout=20)
        if seed == 107:
            self.send_error(503, "Scripted provider failure")
            return
        if seed == 108 and context["role"] in ("planner", "main") and context["round"] == 1:
            self.send_error(503, "Scripted transient provider failure")
            return
        action = provider_action(context)
        text = action if isinstance(action, str) else json.dumps(action)
        payload = {
            "model": "scripted-test-provider",
            "choices": [{"message": {"content": text}}],
            "usage": {"total_tokens": 240_001 if seed == 106 else 73},
        }
        encoded = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ui", action="store_true", help="Also verify Chromium UI with the fixture"
    )
    args = parser.parse_args()
    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    thread = threading.Thread(target=provider.serve_forever, daemon=True)
    thread.start()
    records = []
    with tempfile.TemporaryDirectory(
        prefix="agent-integration-", dir=ROOT / "runtime"
    ) as temporary:
        root = Path(temporary)
        for name in ("python", "crates", "config", "web"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("Cargo.toml", "Cargo.lock", "pyproject.toml", "uv.lock"):
            shutil.copyfile(ROOT / name, root / name)
        (root / ".venv").symlink_to(ROOT / ".venv", target_is_directory=True)
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        environment = {
            **os.environ,
            "PYTHONPATH": str(root / "python"),
            "GENESIS_ROOT": str(root),
            "GENESIS_PORT": str(port),
            "GENESIS_LLM_BASE_URL": f"http://127.0.0.1:{provider.server_port}/v1",
            "GENESIS_LLM_MODEL": "scripted-test-provider",
            "GENESIS_LLM_API": "chat_completions",
            "GENESIS_LLM_STREAM": "false",
            "GENESIS_LLM_API_KEY": "",
        }

        def request(path, body=None, status=200):
            req = urllib.request.Request(
                base + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as response:
                    raw, actual = response.read(), response.status
            except urllib.error.HTTPError as error:
                raw, actual = error.read(), error.code
            assert actual == status, (path, actual, raw[:1500])
            return raw if path.endswith("/bundle") else json.loads(raw)

        def wait_run(run_id):
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                detail = request("/api/runs/" + run_id)
                if detail["run"]["status"] != "running":
                    return detail
                time.sleep(0.1)
            raise AssertionError("Fixture run timed out")

        def create(seed, scenario):
            run = request(
                "/api/runs",
                {
                    "question": "Which synthetic asthma effects replicate?",
                    "seed": seed,
                    "scenario": scenario,
                    "mode": "live",
                },
                201,
            )["run"]
            request(f"/api/runs/{run['id']}/approve", {"plan_sha256": run["plan_sha256"]}, 202)
            return run["id"]

        def browser(*commands):
            result = subprocess.run(
                ["agent-browser", "--session", "genesis-med-fixture", "--json", *commands],
                text=True,
                capture_output=True,
                timeout=15,
            )
            output = json.loads(result.stdout)
            assert result.returncode == 0 and output["success"], output
            return output["data"]

        def active_ui(run_id):
            browser("set", "viewport", "1440", "1000")
            browser("open", base + "/#run/" + run_id)
            browser("wait", "#stop-agent")
            browser("click", "#event-history > summary")
            browser("fill", "#agent-message", "Draft question kept through polling")
            browser(
                "eval",
                "window.genesisBefore=document.querySelector('.execution-title'); "
                "document.getElementById('agent-message').focus(); "
                "document.getElementById('agent-message').setSelectionRange(6,14); true",
            )
            browser(
                "wait",
                "--fn",
                "window.genesisBefore !== document.querySelector('.execution-title')",
            )
            state = browser(
                "eval",
                "({fits:document.documentElement.scrollWidth<=innerWidth,"
                "draft:document.getElementById('agent-message').value,"
                "focused:document.activeElement.id,"
                "start:document.getElementById('agent-message').selectionStart,"
                "end:document.getElementById('agent-message').selectionEnd,"
                "eventsOpen:document.getElementById('event-history').open})",
            )["result"]
            assert state == {
                "fits": True,
                "draft": "Draft question kept through polling",
                "focused": "agent-message",
                "start": 6,
                "end": 14,
                "eventsOpen": True,
            }, state
            browser("set", "viewport", "390", "844")
            browser("eval", "document.getElementById('conversation-area').scrollIntoView(); true")
            assert browser("eval", "document.documentElement.scrollWidth<=innerWidth")["result"]
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
            browser("screenshot", str(ROOT / "docs/evidence" / ("agent-running-" + stamp + ".png")))
            browser("click", "#stop-agent")
            records.append(
                {"scenario": "active fixture UI polling, mobile layout and stop", "checks": state}
            )

        log_path = ROOT / "runtime/agent-integration-server.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(
                [str(ROOT / "target/debug/genesis-api")],
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(100):
                    try:
                        request("/api/system")
                        break
                    except urllib.error.URLError:
                        assert process.poll() is None, log_path.read_text()
                        time.sleep(0.05)
                for seed, scenario in [(101, "signal"), (102, "null"), (103, "overlap")]:
                    run_id = create(seed, scenario)
                    if seed == 101:
                        request(
                            f"/api/runs/{run_id}/messages",
                            {
                                "kind": "question",
                                "text": "What has been verified in this snapshot?",
                            },
                            202,
                        )
                        request(
                            f"/api/runs/{run_id}/messages",
                            {"kind": "steer", "text": "Explain synthetic evidence limitations"},
                            202,
                        )
                    detail = wait_run(run_id)
                    run = detail["run"]
                    assert run["status"] == ("blocked" if scenario == "overlap" else "completed"), (
                        run
                    )
                    if scenario != "overlap":
                        assert run["result"]["verified"]
                        assert run["holdout_used"] == (scenario == "signal")
                        assert len(detail["agent"]["workers"]) == 5
                        assert any(e["stage"] == "completion_rejected" for e in detail["events"])
                    archive = request(f"/api/runs/{run_id}/bundle")
                    with tempfile.TemporaryDirectory(dir=root) as extracted:
                        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                            bundle.extractall(extracted)
                        reproduction = replay(extracted)
                        trace = json.loads((Path(extracted) / "agent_trace.json").read_text())
                    assert reproduction["verified"]
                    if scenario == "signal":
                        signal_run_id = run_id
                        assert any(t.get("rejection") for t in trace["turns"])
                        assert (
                            sum(
                                t["response"].get("decision", {}).get("tool") == "replicate"
                                for t in trace["turns"]
                                if t["response"].get("decision")
                            )
                            == 3
                        )
                        assert (
                            sum(
                                e["details"].get("holdout_used") is True
                                for e in detail["events"]
                                if e["stage"] == "replicate"
                            )
                            == 1
                        )
                    records.append(
                        {
                            "scenario": scenario,
                            "status": run["status"],
                            "calls": detail["agent"]["provider_calls"],
                            "replay": reproduction,
                        }
                    )
                    print(f"PASS scripted {scenario}: {run['status']}", flush=True)

                run_id = create(104, "signal")
                assert Provider.stop_entered.wait(timeout=10)
                request(
                    f"/api/runs/{run_id}/messages",
                    {"kind": "question", "text": "What is running?"},
                    202,
                )
                request(
                    f"/api/runs/{run_id}/messages", {"kind": "steer", "text": "Explain limits"}, 202
                )
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    detail = request(f"/api/runs/{run_id}")
                    if detail["messages"][0]["status"] == "answered":
                        break
                    time.sleep(0.1)
                assert detail["messages"][0]["status"] == "answered"
                assert detail["run"]["status"] == "running"
                assert detail["messages"][1]["status"] == "queued"
                if args.ui:
                    active_ui(run_id)
                else:
                    request(f"/api/runs/{run_id}/stop", {}, 202)
                Provider.stop_release.set()
                detail = wait_run(run_id)
                assert detail["run"]["status"] == "stopped"
                assert not detail["run"]["holdout_used"]
                assert detail["messages"][1]["status"] == "undelivered"
                request(f"/api/runs/{run_id}/messages", {"kind": "steer", "text": "Too late"}, 409)
                records.append(
                    {"scenario": "concurrent question, steering, stop", "status": "passed"}
                )
                print("PASS concurrent question, steering, stop", flush=True)

                for seed, reason in [
                    (105, "no progress"),
                    (106, "token"),
                    (107, "Provider unavailable"),
                ]:
                    run_id = create(seed, "signal")
                    detail = wait_run(run_id)
                    assert detail["run"]["status"] == "stopped", detail["run"]
                    assert reason.lower() in detail["run"]["error"].lower()
                    assert not detail["run"]["holdout_used"]
                    if seed == 107:
                        assert detail["run"]["result"]["llm_used"] is False
                    records.append(
                        {
                            "scenario": reason,
                            "status": "passed",
                            "calls": detail["agent"]["provider_calls"],
                        }
                    )
                    print(f"PASS {reason}", flush=True)
                run_id = create(108, "signal")
                request(
                    f"/api/runs/{run_id}/messages",
                    {"kind": "question", "text": "What has the snapshot verified?"},
                    202,
                )
                detail = wait_run(run_id)
                assert detail["run"]["status"] == "completed", detail["run"]
                assert detail["messages"][0]["status"] == "answered", detail["messages"]
                assert detail["messages"][0]["response"]["provider_calls"] == 2
                assert any(e["stage"] == "provider_retry" for e in detail["events"])
                conversations = list((root / "runtime/chats" / run_id).glob("*/conversation.json"))
                assert len(conversations) == 1
                conversation = json.loads(conversations[0].read_text())
                assert conversation["trace"][0]["observation"].get("provider_error")
                records.append(
                    {
                        "scenario": "transient provider recovery and read-only question",
                        "status": "passed",
                    }
                )
                print("PASS transient provider recovery and read-only question", flush=True)
                if args.ui:
                    subprocess.run(
                        [
                            str(ROOT / ".venv/bin/python"),
                            str(ROOT / "scripts/ui_smoke.py"),
                            "--url",
                            base,
                            "--live-run",
                            signal_run_id,
                            "--session",
                            "genesis-med-fixture",
                            "--scripted-provider",
                        ],
                        cwd=ROOT,
                        check=True,
                    )
            except Exception:
                failure = (
                    ROOT
                    / "runtime"
                    / ("agent-integration-failure-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f"))
                )
                shutil.copytree(root / "runtime/runs", failure)
                errors = []
                for trace_path in failure.glob("*/agent_trace.json"):
                    for turn in json.loads(trace_path.read_text())["turns"]:
                        observation = turn.get("observation") or {}
                        if observation.get("tool_error") or observation.get("completion_rejected"):
                            errors.append(
                                {
                                    "session": turn["session_id"],
                                    "round": turn["round"],
                                    "observation": observation,
                                }
                            )
                evidence = {
                    "at": datetime.now(UTC).isoformat(),
                    "passed": False,
                    "provider": "scripted test fixture, no real AI",
                    "preserved_runs": str(failure.relative_to(ROOT)),
                    "errors": errors,
                }
                report = ROOT / "docs/evidence" / (failure.name + ".json")
                report.write_text(json.dumps(evidence, indent=2) + "\n")
                print(json.dumps(evidence, indent=2), flush=True)
                raise
            finally:
                Provider.stop_release.set()
                process.terminate()
                process.wait(timeout=10)
                provider.shutdown()
    evidence = {
        "at": datetime.now(UTC).isoformat(),
        "provider": "scripted test fixture, no real AI",
        "passed": True,
        "checks": records,
    }
    output = ROOT / "docs/evidence/agent-loop-scripted.json"
    output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"Evidence written to {output}")


if __name__ == "__main__":
    main()
