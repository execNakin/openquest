#!/usr/bin/env python3
"""HTTP acceptance with synthetic network and scripted model fixtures; no real AI."""

import argparse
import hashlib
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from genesis_science.investigation_replay import replay

ROOT = Path(__file__).resolve().parents[1]


def choose(context):
    usage, evidence = context.get("resource_use"), context.get("evidence")
    medical = context["brief"].get("research_mode") == "medical"

    def action(tool, arguments):
        return {
            "tool": tool,
            "arguments": arguments,
            "summary": "Scripted test decision; no genuine AI inference",
        }

    if context.get("agent") == "Reader":
        index = Provider.readers.wait(timeout=10)
        if context["brief"]["constraints"] in ("mode:cancel-team", "mode:restart-team"):
            if index == 0:
                Provider.entered.set()
            Provider.release.wait(timeout=20)
        return action(
            "record_evidence",
            {
                "id": context["job"],
                "source_id": context["sources"][0]["record_id"],
                "locator": "abstract",
                "quote": "measurements depend on conditions",
                "relation": "limitation",
                "claim": "Synthetic example only",
                "uncertainty": "No real measurements",
                "limitations": "Synthetic data only",
            },
        )
    if context.get("agent") == "Main":
        assert context["directions"][0] == "Compare synthetic conditions"
        if context["brief"]["constraints"] == "mode:cancel-team":
            assert any(t["name"] == "spawn_readers" for t in context["tools"])
            return action("spawn_readers", {"focus": "Compare synthetic conditions"})
        return action("set_gaps", {"gaps": ["Synthetic data only"]})
    if context["brief"]["constraints"] == "mode:rounds":
        return action("set_gaps", {"gaps": [f"Synthetic round fixture {usage['model_calls']}"]})
    if usage["actions"] == 0:
        return action("finish", {"reason": "Deliberately premature fixture completion"})
    if usage["actions"] == 1:
        return action("shell", {"command": "must never execute"})
    for branch in context["plan"]["branches"]:
        if not any(s["branch_id"] == branch["id"] for s in context["search_history"]):
            return action("search_branch", {"branch_id": branch["id"]})
    if medical and len(evidence) < 3:
        return action(
            "record_evidence_batch",
            {
                "items": [
                    {
                        "id": f"E{n + 1}",
                        "source_id": s["record_id"],
                        "locator": "abstract",
                        "quote": "measurements depend on conditions",
                        "claim": "Synthetic biomedical interpretation; no clinical finding.",
                        "relation": "limitation" if n == 2 else "support",
                        "limitations": "Synthetic fixture has no scientific validity",
                        "uncertainty": "Independent research is required",
                    }
                    for n, s in enumerate(context["sources"][:3])
                ]
            },
        )
    if len(evidence) < 2:
        source = context["sources"][len(evidence)]
        return action(
            "record_evidence",
            {
                "id": f"E{len(evidence) + 1}",
                "source_id": source["record_id"],
                "locator": "abstract",
                "quote": "invented impossible fixture quote"
                if usage["actions"] == 4
                else "measurements depend on conditions",
                "claim": "Synthetic fixture interpretation only; context requires investigation.",
                "relation": "support" if not evidence else "conflict",
                "limitations": "Synthetic fixture, not authentic scholarly evidence",
                "uncertainty": "No scientific conclusion follows from this fixture",
            },
        )
    if len(context["ideas"]) < 2:
        return action(
            "save_idea",
            {
                "id": f"I{len(context['ideas']) + 1}",
                "title": "Synthetic alternative fixture " + str(len(context["ideas"]) + 1),
                "evidence_ids": ["E1", "E2"],
                "reasoning_bridge": "Illustrate a proposed comparison without claiming findings.",
                "assumptions": ["Conditions can be controlled"],
                "novelty": "Preliminary fixture idea; novelty has not been established",
                "feasibility": ["Can appropriate measurements be made?"],
                "risks": ["Measurement conditions may differ"],
                "falsifiers": ["No measurable difference in controlled conditions"],
            },
        )
    if medical and not context["medical_review"]:
        return action(
            "review_medical",
            {
                "research_question": "Which synthetic hypothesis needs independent testing?",
                "appraisals": [
                    {
                        "evidence_id": e["id"],
                        "study_type": "unassessed",
                        "population": "Not established from synthetic text",
                        "intervention": "Not established from synthetic text",
                        "comparator": "No measured comparator in this fixture",
                        "outcomes": "No real outcomes in synthetic fixtures",
                        "limitations": "Synthetic fixture, not authentic research",
                    }
                    for e in evidence
                ],
                "comparisons": [
                    {
                        "idea_id": i["id"],
                        "evidence_ids": [e["id"] for e in evidence],
                        "potential_benefit": "Demonstrate a testable research contract only",
                        "risks": "Synthetic evidence cannot establish scientific validity",
                        "feasibility": "Requires independent authentic evidence",
                        "uncertainty": "All scientific conclusions remain unknown",
                        "rationale": "Contract comparison; no validated efficacy",
                    }
                    for i in context["ideas"]
                ],
                "selected_idea_id": "I1",
                "selection_reason": "Synthetic prioritization only; no probability of success",
                "critical_challenges": [
                    {
                        "concern": "Synthetic evidence cannot establish a biomedical finding",
                        "evidence_ids": ["E3"],
                        "required_check": "Retrieve authentic evidence and freeze validation",
                    },
                    {
                        "concern": "No independent observations exist for either hypothesis",
                        "evidence_ids": ["E1"],
                        "required_check": "Independently test before interpreting any effect",
                    },
                ],
                "next_validation": "Audit authentic data and preregister an independent validation",
            },
        )
    if not any(i["selected"] for i in context["ideas"]):
        return action(
            "develop_idea",
            {
                "idea_id": "I1",
                "proposal": {
                    key: value
                    for key, value in zip(
                        [
                            "hypothesis",
                            "method",
                            "measures",
                            "comparisons",
                            "success_criteria",
                            "failure_criteria",
                            "resources",
                            "ethics",
                        ],
                        [
                            "A measurable condition difference is proposed, not demonstrated",
                            "Compare controlled conditions using repeated measurements",
                            "Measure differences and instrument uncertainty",
                            "Use a reference surface under the same conditions",
                            "Preregister a threshold beyond measurement uncertainty",
                            "No measurable difference or the opposite direction",
                            "Calibrated instruments and controlled conditions",
                            "No personal data; review risks before a physical experiment",
                        ],
                        strict=True,
                    )
                },
            },
        )
    if medical and any(g.startswith("Search has not started") for g in context["gaps"]):
        return action(
            "set_gaps", {"gaps": ["Synthetic evidence cannot support biomedical findings"]}
        )
    if context["brief"]["constraints"] == "mode:longreport":
        index = len((context["report"] or {}).get("sections", []))
        if index < 27:
            outline = context["workflow_guidance"]["report_writing"]["recommended_outline"]
            kind = outline[index] if index < len(outline) else "synthesis"
            citation = evidence[min(index, len(evidence) - 1)]["id"]
            prose = (
                "Synthetic storage stress fixture only; this repeated paragraph tests lossless "
                "report persistence and is not a scientific interpretation or a quality report. "
                "No experiment, clinical result, participant feedback or genuine AI "
                "is represented. "
                "ข้อเสนอและข้อจำกัดในข้อความสังเคราะห์ใช้ทดสอบระบบเท่านั้น.\n\n"
            )
            return action(
                "write_report_section",
                {
                    "title": "Synthetic long report storage fixture",
                    "index": index,
                    "section": {
                        "kind": kind,
                        **(
                            {}
                            if kind == "source_facts"
                            else {"text": prose * (24 if index == 3 else 3)}
                        ),
                        "citations": [citation] if kind != "limitations" else [],
                    },
                },
            )
        return action("finish", {"reason": "Synthetic long report contract checks satisfied"})
    if not context["report"]:
        return action(
            "write_report",
            {
                "title": "Synthetic contract acceptance report",
                "sections": [
                    {"kind": "source_facts", "citations": ["E1"]},
                    {
                        "kind": "synthesis",
                        "text": "Synthetic context illustrates limitations only.",
                        "citations": ["E1", "E2", "E3"] if medical else ["E1", "E2"],
                    },
                    {
                        "kind": "speculative_ideas",
                        "text": "Two speculative alternatives need review.",
                        "citations": ["E1"],
                    },
                    {
                        "kind": "proposed_experiments",
                        "text": "A controlled comparison is proposed only.",
                        "citations": ["E2"],
                    },
                    {
                        "kind": "limitations",
                        "text": "These are synthetic fixtures, not real evidence.",
                        "citations": [],
                    },
                ],
            },
        )
    return action("finish", {"reason": "Synthetic workflow contract checks satisfied"})


class Provider(BaseHTTPRequestHandler):
    readers = threading.Barrier(2)
    entered, release = threading.Event(), threading.Event()
    root = None

    def log_message(self, *_):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        context = json.loads(request["input"][-1]["content"])
        mode = context["brief"]["constraints"]
        if mode == "mode:team" and context.get("agent") == "Planner" and not self.release.is_set():
            self.entered.set()
            self.release.wait(timeout=20)
        if mode in {"mode:stop", "mode:restart"}:
            self.entered.set()
            self.release.wait(timeout=20)
        if mode == "mode:ui_live" and not (self.root / "runtime/ui-model-release").exists():
            (self.root / "runtime/ui-model-entered").write_text("Synthetic provider is waiting")
            deadline = time.monotonic() + 45
            while not (self.root / "runtime/ui-model-release").exists():
                if time.monotonic() >= deadline:
                    self.send_error(503, "Synthetic UI test was not released in time")
                    return
                time.sleep(0.05)
        if mode == "mode:provider_failure":
            self.send_error(503, "Scripted provider outage")
            return
        decision = choose(context)
        if mode == "mode:team" and context.get("agent") == "Planner":
            for i, item in enumerate(context["evidence"], 1):
                decision = json.loads(
                    json.dumps(decision).replace(f'"E{i}"', json.dumps(item["id"]))
                )
        if mode in {"mode:stop", "mode:restart", "mode:unknown"}:
            decision = {
                "tool": "search_branch",
                "arguments": {"branch_id": "background"},
                "summary": "Scripted in-flight action, cancelled if stopped",
            }
        raw = "{malformed scripted response" if mode == "mode:invalid" else json.dumps(decision)
        response = {
            "status": "completed",
            "model": "scripted-research-fixture",
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": raw}],
                }
            ],
            "usage": {}
            if mode == "mode:unknown"
            else {"total_tokens": 400_001 if mode == "mode:tokens" else 73},
        }
        events = [
            {"type": "response.output_text.delta", "delta": raw},
            {"type": "response.completed", "response": response},
        ]
        body = "".join("data: " + json.dumps(event) + "\n\n" for event in events).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ui", action="store_true")
    parser.add_argument("--team-only", action="store_true")
    args = parser.parse_args()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    root = ROOT / "runtime" / ("investigation-fixture-" + stamp)
    root.mkdir(parents=True)
    (root / "runtime").mkdir()
    (root / "shim").mkdir()
    for name in ("python", "web", "config", ".venv"):
        (root / name).symlink_to(ROOT / name, target_is_directory=True)
    shutil.copyfile(
        ROOT / "python/tests/fixtures/investigation_network.py", root / "shim/sitecustomize.py"
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    Provider.root = root
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    environment = os.environ | {
        "GENESIS_ROOT": str(root),
        "GENESIS_PORT": str(port),
        "PYTHONPATH": str(root / "shim") + os.pathsep + str(ROOT / "python"),
        "GENESIS_LLM_BASE_URL": f"http://127.0.0.1:{provider.server_port}/v1",
        "GENESIS_LLM_MODEL": "scripted-research-fixture",
        "GENESIS_LLM_API": "responses",
        "GENESIS_LLM_STREAM": "true",
        "GENESIS_LLM_API_KEY": "",
    }
    checks = []
    report = {
        "at": datetime.now(UTC).isoformat(),
        "passed": False,
        "provider": "Scripted model and synthetic API fixtures; not genuine AI or papers",
        "fixture_root": str(root.relative_to(ROOT)),
        "checks": checks,
    }
    log = (root / "server.log").open("w")
    process = None

    def request(path, body=None, expected=200):
        req = urllib.request.Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                raw, status = response.read(), response.status
        except urllib.error.HTTPError as error:
            raw, status = error.read(), error.code
        assert status == expected, (path, status, raw[:1000])
        if path.endswith(("/bundle", "/report")):
            return raw
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            assert status >= 400, "Success response must be JSON"
            return {"error": raw.decode()}

    def boot():
        nonlocal process
        process = subprocess.Popen(
            [str(ROOT / "target/debug/genesis-api")],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        for _ in range(100):
            try:
                request("/api/system")
                return
            except urllib.error.URLError:
                assert process.poll() is None, (root / "server.log").read_text()
                time.sleep(0.05)
        raise AssertionError("Server did not start")

    def detail(identity):
        return request("/api/investigations/" + identity)

    def wait(identity, seconds=90):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            value = detail(identity)
            if value["investigation"]["state"]["status"] != "running":
                return value
            time.sleep(0.1)
        raise AssertionError("Scripted investigation deadline")

    def create(topic, mode="", budget=None, research_mode="general"):
        value = request(
            "/api/investigations",
            {"topic": topic, "constraints": mode, "research_mode": research_mode},
            201,
        )
        identity = value["investigation"]["id"]
        if budget:
            plan = value["investigation"]["state"]["plan"]
            plan["budget"].update(budget)
            action(identity, "revise_plan", plan)
        return identity

    def action(identity, tool, arguments, expected=200):
        return request(
            f"/api/investigations/{identity}/actions",
            {
                "revision": detail(identity)["investigation"]["revision"],
                "tool": tool,
                "arguments": arguments,
            },
            expected,
        )

    def start(identity):
        return request(
            f"/api/investigations/{identity}/start",
            {"revision": detail(identity)["investigation"]["revision"], "parallel": False},
            202,
        )

    def activity(identity, after=None, last_id=None):
        suffix = "" if after is None else f"?after={after}"
        headers = {} if last_id is None else {"Last-Event-ID": str(last_id)}
        req = urllib.request.Request(
            f"{base}/api/investigations/{identity}/events{suffix}", headers=headers
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            assert response.headers["Content-Type"].startswith("text/event-stream")
            data, cursor = [], None
            for line in response:
                if line.startswith(b"id:"):
                    cursor = int(line[3:].strip())
                elif line.startswith(b"data:"):
                    data.append(line[5:].strip())
                elif not line.strip() and data:
                    value = json.loads(b"\n".join(data))
                    assert value["chain_verified"]
                    assert cursor == value["detail"]["investigation"]["revision"]
                    assert all("state" not in e and "arguments" not in e for e in value["activity"])
                    return value
        raise AssertionError("No live progress event delivered")

    def check(name):
        checks.append(name)
        print("PASS " + name, flush=True)

    def audit_bundle(identity):
        raw = request(f"/api/investigations/{identity}/bundle")
        destination = root / "exports" / identity
        destination.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            assert archive.testzip() is None
            assert all(Path(name).name == name for name in archive.namelist())
            archive.extractall(destination)
        result = replay(destination)
        assert result["verified"]
        return destination, result, hashlib.sha256(raw).hexdigest()

    try:
        boot()
        assert b"workspace.js" in urllib.request.urlopen(base).read()
        assert b"app.js" in urllib.request.urlopen(base + "/legacy.html").read()
        request("/api/investigations", {"topic": "patient record for person@example.org"}, 422)
        request("/api/investigations", {"topic": "Public idea", "url": "file:///bad"}, 422)
        completed = []
        team_id = create("Synthetic medical-contract team", "mode:team")
        path = f"/api/investigations/{team_id}"
        plan = detail(team_id)["investigation"]["state"]["plan"]
        plan["branches"][1]["provider"] = "europe_pmc"
        action(team_id, "revise_plan", plan)
        Provider.entered.clear()
        request(path + "/start", {"revision": detail(team_id)["investigation"]["revision"]}, 202)
        assert Provider.entered.wait(15)
        assert detail(team_id)["investigation"]["state"]["pending_operation"]["agent"] == "Planner"
        request(path + "/steer", {"message": "Compare synthetic conditions"})
        Provider.release.set()
        value = wait(team_id)
        state = value["investigation"]["state"]
        assert state["status"] == "completed", (
            state["stop_reason"],
            state["team"],
            state["last_observation"],
        )
        jobs = state["team"]["jobs"]
        assert state["team"]["handled"] == 1 and len(jobs) == 4
        assert all(j["status"] == "accepted" for j in jobs[2:])
        assert set(jobs[2]["sources"]).isdisjoint(jobs[3]["sources"])
        events = request(path + "/history")["history"]
        agents = [
            e["observation"]["provider"]["agent"] for e in events if e["action"] == "model_response"
        ]
        assert agents[:5] == [
            "Reader",
            "Reader",
            "Planner",
            "Main",
            "Planner",
        ]
        assert [e["action"] for e in events if e["action"].startswith("search_")] == [
            "search_reserved"
        ] * 2 + ["search_observation"] * 2
        assert value["citation_audit"]["valid"] and audit_bundle(team_id)[1]["verified"]
        report["team_id"] = team_id
        check(
            "Synthetic Main handoff, overlapping searches, simultaneous readers, "
            "Planner report and replay"
        )
        for mode in ("cancel-team", "restart-team"):
            Provider.entered.clear()
            Provider.release.clear()
            identity = create("Synthetic concurrent readers " + mode, "mode:" + mode)
            path = f"/api/investigations/{identity}"
            if mode == "cancel-team":
                action(identity, "search_branch", {"branch_id": "background"}, 202)
                assert wait(identity)["investigation"]["state"]["status"] == "ready"
                request(path + "/steer", {"message": "Compare synthetic conditions"})
            request(
                path + "/start", {"revision": detail(identity)["investigation"]["revision"]}, 202
            )
            assert Provider.entered.wait(15)
            if mode == "cancel-team":
                request(path + "/stop", {})
                state = wait(identity, 5)["investigation"]["state"]
                expected = "cancelled"
            else:
                process.terminate()
                process.wait(timeout=10)
                boot()
                state = detail(identity)["investigation"]["state"]
                expected = "interrupted"
            Provider.release.set()
            assert state["status"] == expected and not state["evidence"]
            assert [j["status"] for j in state["team"]["jobs"] if j["kind"] == "reader"] == [
                expected
            ] * 2
            assert state["usage"]["unknown_usage"] == 2
            assert state["usage"]["model_calls"] == (3 if mode == "cancel-team" else 2)
            if mode == "cancel-team":
                assert all(j["parent"] == "Main" for j in state["team"]["jobs"])
            assert state["pending_operation"] is None
            audit_bundle(identity)
            check("Synthetic simultaneous readers " + expected + " with both attempts retained")
        if args.team_only:
            report["passed"] = True
            return
        for topic in ["Urban cooling materials", "Music education", "Quantum sensors"]:
            identity = create(topic)
            initial = detail(identity)
            assert not initial["investigation"]["state"]["llm_used"]
            start(identity)
            value = wait(identity)
            state = value["investigation"]["state"]
            assert state["status"] == "completed", state["stop_reason"]
            assert value["citation_audit"]["valid"] and value["coverage"]["criteria_met"]
            assert state["usage"]["searches"] == 2 and len(state["ideas"]) == 2
            history = request(f"/api/investigations/{identity}/history")["history"]
            assert sum(r["action"] == "action_rejected" for r in history) == 3
            assert any(r["observation"].get("decision", {}).get("tool") == "shell" for r in history)
            exported, result, digest = audit_bundle(identity)
            assert result["citation_audit_valid"]
            assert (
                request(f"/api/investigations/{identity}/report")
                == (exported / "report.md").read_bytes()
            )
            report.setdefault("completed", []).append(
                {"id": identity, "topic": topic, "bundle_sha256": digest, "audit": result}
            )
            completed.append(identity)
            check("Iterative plan/evidence/alternatives/proposal/report/export: " + topic)
        identity = completed[0]
        medical_id = create("Synthetic medical-contract asthma research", research_mode="medical")
        initial_medical = detail(medical_id)
        start(medical_id)
        med = wait(medical_id)
        med_state = med["investigation"]["state"]
        assert med_state["status"] == "completed", med_state["stop_reason"]
        assert med["medical_review_check"]["current"] and med["citation_audit"]["valid"]
        assert len(med_state["evidence"]) == 3 and len(med_state["ideas"]) == 2
        exported, result, digest = audit_bundle(medical_id)
        assert result["medical_review_current"] and (exported / "medical_review.json").exists()
        assert "NEMESIS" in (exported / "report.md").read_text()
        medical_history = request(f"/api/investigations/{medical_id}/history")["history"]
        assert any(r["action"] == "review_medical" for r in medical_history)
        report["medical"] = {"id": medical_id, "audit": result, "bundle_sha256": digest}
        # A batch with one invalid member must preserve the entire pre-action artifact set.
        before = detail(medical_id)["investigation"]["state"]
        items = [
            before["evidence"][0] | {"id": "EA"},
            before["evidence"][1]
            | {"id": "EB", "quote": "This fabricated passage does not occur anywhere"},
        ]
        action(medical_id, "record_evidence_batch", {"items": items}, 409)
        assert detail(medical_id)["investigation"]["state"]["evidence"] == before["evidence"]
        edited = before["evidence"][0] | {"claim": "Revised synthetic medical interpretation"}
        action(medical_id, "record_evidence", edited)
        assert not detail(medical_id)["medical_review_check"]["current"]
        request(f"/api/investigations/{medical_id}/report", expected=409)
        action(medical_id, "finish", {"reason": "Must reject a stale critique"}, 409)
        _, stale, _ = audit_bundle(medical_id)
        assert not stale["medical_review_current"] and not stale["citation_audit_valid"]
        action(medical_id, "review_medical", before["medical_review"]["review"])
        action(medical_id, "finish", {"reason": "Rechecked current synthetic medical artifacts"})
        audit_bundle(medical_id)
        assert (
            initial_medical["investigation"]["state"]["plan"]["budget"]
            == med_state["plan"]["budget"]
        )
        check(
            "Medical appraisal/critique/selection/export/replay; "
            "stale review and atomic evidence batch"
        )
        live = activity(medical_id)
        assert len(live["activity"]) == live["detail"]["investigation"]["revision"] + 1
        roles = {
            e["observation"]["provider"]["research_role"]
            for e in live["activity"]
            if e["action"] == "model_response"
        }
        assert roles == {"ARCHIVIST", "HYPOTHESIS", "NEMESIS", "REPORTER"}, roles
        searches = [e for e in live["activity"] if e["action"] == "search_observation"]
        saved_searches = live["detail"]["investigation"]["state"]["searches"]
        assert [e["observation"]["search"] for e in searches] == [
            {
                "provider": s["provider"],
                "query": s["query"],
                "status": s["status"],
                "error_code": s.get("error_code"),
                "returned": len(s["records"]),
            }
            for s in saved_searches
        ]
        request(f"/api/investigations/{medical_id}/events?after=999999", expected=409)
        request(
            "/api/investigations/00000000-0000-4000-8000-000000000001/events",
            expected=404,
        )
        report["live_roles"] = sorted(roles)
        check("Automatic SSE history contains actual tool results and all four recorded roles")
        value = detail(identity)
        state, revision = value["investigation"]["state"], value["investigation"]["revision"]
        request(
            f"/api/investigations/{identity}/actions",
            {
                "revision": revision - 1,
                "tool": "set_gaps",
                "arguments": {"gaps": ["Stale edit must fail"]},
            },
            409,
        )
        original = state["sources"]
        evidence = state["evidence"][0]
        for arguments in [
            evidence | {"quote": "Fabricated result never observed"},
            evidence | {"locator": "invented/table"},
        ]:
            action(identity, "record_evidence", arguments, 409)
        bad_report = json.loads(json.dumps(state["report"]))
        bad_report["sections"][1]["text"] = "Unsupported reference https://doi.org/10.9999/fake"
        action(identity, "write_report", bad_report, 409)
        action(
            identity,
            "exclude_source",
            {
                "source_id": evidence["source_id"],
                "excluded": True,
                "reason": "Synthetic out-of-scope exclusion",
            },
        )
        assert not detail(identity)["citation_audit"]["valid"]
        request(f"/api/investigations/{identity}/report", expected=409)
        _, result, _ = audit_bundle(identity)
        assert not result["citation_audit_valid"]
        action(
            identity,
            "exclude_source",
            {
                "source_id": evidence["source_id"],
                "excluded": False,
                "reason": "Restore after checking fixture scope",
            },
        )
        assert detail(identity)["investigation"]["state"]["sources"] == original
        edited = state["ideas"][0] | {"title": "Edited synthetic alternative"}
        action(identity, "save_idea", edited)
        assert detail(identity)["investigation"]["state"]["ideas"][0]["proposal"]
        action(identity, "finish", {"reason": "Rechecked after fixture artifact edits"})
        check("Stale edits, fabricated quotes/locators/references, exclusions, restored drafts")

        manual = create("Synthetic adapter coverage")
        for index, (adapter, query) in enumerate(
            [
                ("crossref", "fail-source"),
                ("crossref", "empty-source"),
                ("arxiv", "quantum sensors"),
                ("clinical_trials", "trial metadata"),
                ("europe_pmc", "licensed research"),
            ]
        ):
            plan = detail(manual)["investigation"]["state"]["plan"]
            plan["branches"][0].update(provider=adapter, query=query)
            action(manual, "revise_plan", plan)
            action(manual, "search_branch", {"branch_id": "background"}, 202)
            value = wait(manual)
            state = value["investigation"]["state"]
            # The first 503 consumes both the primary and the fallback search.
            assert state["usage"]["searches"] == len(state["searches"]) == index + 2
            if index == 0:
                assert [(s["provider"], s["error_code"]) for s in state["searches"]] == [
                    ("crossref", "http_503"), ("openaire", "http_503")
                ]
            actual = state["searches"][-1]
            assert actual["status"] == ("unavailable" if index == 0 else "ok"), actual
            if index == 1:
                assert actual["records"] == [] and state["sources"] == []
                assert value["coverage"]["successful_rounds"] == 1
                assert value["coverage"]["included_sources"] == 0
                assert value["coverage"]["criteria_met"] is False
        source = next(s for s in value["investigation"]["state"]["sources"] if s.get("pmcid"))
        action(manual, "open_source", {"source_id": source["record_id"]}, 202)
        opened = wait(manual)["investigation"]["state"]
        assert opened["documents"][0]["access_level"] == "full_text"
        action(manual, "open_source", {"source_id": source["record_id"]}, 202)
        assert wait(manual)["investigation"]["state"]["usage"]["opens"] == 1
        audit_bundle(manual)
        check(
            "Four adapters, failed/zero distinction, licensed opening, saved reuse and accounting"
        )

        versions = create("Synthetic source-version and exclusion review")
        originals = None
        for query in ["shared-work original", "shared-work richer", "shared-work retracted"]:
            plan = detail(versions)["investigation"]["state"]["plan"]
            plan["branches"][0]["query"] = query
            if "retracted" in query:
                plan["branches"][0]["provider"] = "europe_pmc"
            action(versions, "revise_plan", plan)
            action(versions, "search_branch", {"branch_id": "background"}, 202)
            value = wait(versions)
            state = value["investigation"]["state"]
            if originals is None:
                originals = state["sources"]
            assert state["sources"][:2] == originals
            if "richer" in query:
                assert len(state["sources"]) == 4
                assert value["coverage"]["included_sources"] == 2
                version = state["sources"][2]
                assert version["canonical_id"] == originals[0]["record_id"]
                assert any(
                    link["differing_fields"] for link in state["searches"][-1]["inventory_links"]
                )
                action(
                    versions,
                    "record_evidence",
                    {
                        "id": "EV",
                        "source_id": version["record_id"],
                        "locator": "abstract",
                        "quote": "Richer saved observation",
                        "relation": "limitation",
                        "claim": "Synthetic later observation is addressable without rewriting",
                        "limitations": "Synthetic source only",
                        "uncertainty": "Unvalidated fixture",
                    },
                )
                action(
                    versions,
                    "exclude_source",
                    {
                        "source_id": originals[0]["record_id"],
                        "excluded": True,
                        "reason": "Synthetic canonical source exclusion",
                    },
                )
                value = detail(versions)
                assert value["source_checks"][version["record_id"]]["excluded"]
                assert value["coverage"]["included_sources"] == 1
                assert not value["citation_audit"]["valid"]
                action(
                    versions,
                    "exclude_source",
                    {
                        "source_id": version["record_id"],
                        "excluded": False,
                        "reason": "Restore all versions after checking shared work identity",
                    },
                )
                assert detail(versions)["citation_audit"]["valid"]
            if "retracted" in query:
                assert value["coverage"]["included_sources"] == 0
                assert not value["citation_audit"]["valid"]
        audit_bundle(versions)
        check(
            "Richer/conflicting observations retain originals and canonical exclusions/retractions"
        )

        network = create("Synthetic in-flight retrieval cancellation")
        plan = detail(network)["investigation"]["state"]["plan"]
        plan["branches"][0]["query"] = "blocked-network cancellation boundary"
        action(network, "revise_plan", plan)
        action(network, "search_branch", {"branch_id": "background"}, 202)
        deadline = time.monotonic() + 15
        while not (root / "runtime/network-entered").exists():
            assert time.monotonic() < deadline, "Synthetic search did not enter network"
            time.sleep(0.05)
        reserved = detail(network)["investigation"]["state"]
        assert reserved["usage"]["searches"] == 1 and reserved["pending_operation"]
        live = activity(network)
        assert live["detail"]["progress"]["pending"]["kind"] == "search"
        assert live["detail"]["investigation"]["state"]["status"] == "running"
        cursor = live["detail"]["investigation"]["revision"]
        request(f"/api/investigations/{network}/stop", {})
        (root / "runtime/network-release").write_text("Release owned synthetic request")
        state = wait(network)["investigation"]["state"]
        assert state["status"] == "cancelled" and state["usage"]["searches"] == 1
        assert len(state["searches"]) == 1 and len(state["sources"]) == 2
        assert state["pending_operation"] is None and state["usage"]["model_calls"] == 0
        resumed = activity(network, after=0, last_id=cursor)
        assert all(e["revision"] > cursor for e in resumed["activity"])
        assert any(e["action"] == "search_observation" for e in resumed["activity"])
        assert resumed["detail"]["investigation"]["state"]["status"] == "cancelled"
        assert resumed == activity(network, after=cursor)
        audit_bundle(network)
        check("Cancellation retains a reserved in-flight search and its actual final observation")

        for mode, status, calls in [
            ("provider_failure", "failed", 3),
            ("invalid", "failed", 3),
            ("tokens", "budget_exhausted", 1),
            ("unknown", "budget_exhausted", 1),
        ]:
            identity = create(
                "Synthetic failure and limit checks",
                "mode:" + mode,
                {"model_calls": 1}
                if mode == "unknown"
                else {"tokens": 180_000}
                if mode == "tokens"
                else None,
            )
            start(identity)
            value = wait(identity)["investigation"]["state"]
            assert value["status"] == status and value["usage"]["model_calls"] == calls, value
            if mode == "tokens":
                assert value["usage"]["actions"] == 0
            if mode in {"unknown", "provider_failure"}:
                assert value["usage"]["unknown_usage"] == calls
            audit_bundle(identity)
            check("Bounded " + mode + " retains partial evidence and explicit reason")

        recoveries = create("Synthetic bounded recovery exhaustion", "mode:provider_failure")
        for attempt in range(4):
            start(recoveries)
            value = wait(recoveries)
            state = value["investigation"]["state"]
            assert state["status"] == "failed" and state["usage"]["model_calls"] == 3 * (
                attempt + 1
            )
            request(
                f"/api/investigations/{recoveries}/recover",
                {
                    "revision": value["investigation"]["revision"],
                },
                409 if attempt == 3 else 200,
            )
            recovered = detail(recoveries)["investigation"]["state"]
            assert recovered["usage"]["recoveries"] == min(attempt + 1, 3)
            assert recovered["usage"]["model_calls"] == state["usage"]["model_calls"]
        audit_bundle(recoveries)
        check("Three explicit recoveries preserve attempts; fourth recovery is rejected")

        for mode in ["stop", "restart"]:
            Provider.entered.clear()
            Provider.release.clear()
            identity = create("Synthetic in-flight boundary", "mode:" + mode)
            start(identity)
            assert Provider.entered.wait(timeout=15)
            live = activity(identity)
            assert live["detail"]["progress"]["pending"]["kind"] == "model"
            assert live["detail"]["progress"]["pending"]["role"] == "ARCHIVIST"
            action(identity, "set_gaps", {"gaps": ["Concurrent edit"]}, 409)
            request(f"/api/investigations/{identity}/bundle", expected=409)
            if mode == "stop":
                request(f"/api/investigations/{identity}/stop", {})
                Provider.release.set()
                value = wait(identity)
                assert value["investigation"]["state"]["status"] == "cancelled"
            else:
                process.terminate()
                process.wait(timeout=10)
                Provider.release.set()
                boot()
                value = detail(identity)
                assert value["investigation"]["state"]["status"] == "interrupted"
                assert value["investigation"]["state"]["usage"]["unknown_usage"] == 1
            assert value["investigation"]["state"]["usage"]["searches"] == 0
            count = value["investigation"]["state"]["usage"]["model_calls"]
            request(
                f"/api/investigations/{identity}/recover",
                {"revision": value["investigation"]["revision"]},
            )
            recovered = detail(identity)["investigation"]["state"]
            assert recovered["status"] == "ready" and recovered["usage"]["model_calls"] == count
            assert recovered["usage"]["recoveries"] == 1
            audit_bundle(identity)
            check(
                "In-flight " + mode + ": no next tool, no automatic retry, consumed call retained"
            )

        long_id = create(
            "Synthetic medical-contract lossless long report",
            "mode:longreport",
            research_mode="medical",
        )
        start(long_id)
        long_value = wait(long_id)
        long_state = long_value["investigation"]["state"]
        assert long_state["status"] == "completed", long_state["stop_reason"]
        sections = long_state["report"]["sections"]
        assert len(sections) == 27 and len(sections[3]["text"]) > 6000
        exported, long_audit, long_hash = audit_bundle(long_id)
        assert json.loads((exported / "report.json").read_text()) == long_state["report"]
        assert sections[3]["text"] in (exported / "report.md").read_text()
        assert (
            request(f"/api/investigations/{long_id}/report")
            == (exported / "report.md").read_bytes()
        )
        long_live = activity(long_id)
        assert sum(e["action"] == "write_report_section" for e in long_live["activity"]) == 27
        report["long_report"] = {
            "id": long_id,
            "sections": len(sections),
            "characters": sum(len(s["text"]) for s in sections),
            "largest_section": max(len(s["text"]) for s in sections),
            "audit": long_audit,
            "bundle_sha256": long_hash,
        }
        check(
            "Incremental medical long report: 27 sections, over 6000 characters, "
            "exact export and replay"
        )

        large_id = create("Synthetic large Unicode editor draft")
        large_report = {
            "title": "Synthetic Unicode request boundary fixture",
            "sections": [
                {"kind": "limitations", "text": "ข้อจำกัดสังเคราะห์. " * 400, "citations": []}
                for _ in range(100)
            ],
        }
        assert len(json.dumps(large_report).encode()) > 512 * 1024
        large_state = action(large_id, "write_report", large_report)["investigation"]["state"]
        assert large_state["report"] == large_report
        assert not detail(large_id)["citation_audit"]["valid"]
        assert json.loads((audit_bundle(large_id)[0] / "report.json").read_text()) == large_report
        check("A 100-section Unicode editor draft exceeds 512 KiB and saves without truncation")

        rounds = create("Synthetic exact 100 round boundary", "mode:rounds", {"actions": 160})
        start(rounds)
        round_state = wait(rounds, seconds=240)["investigation"]["state"]
        assert round_state["status"] == "budget_exhausted", round_state["stop_reason"]
        assert round_state["usage"]["model_calls"] == round_state["usage"]["actions"] == 100
        round_history = request(f"/api/investigations/{rounds}/history")["history"]
        assert sum(e["action"] == "model_request" for e in round_history) == 100
        assert sum(e["action"] == "model_response" for e in round_history) == 100
        assert any(e["action"] == "model_budget_exhausted" for e in round_history)
        report["round_boundary"] = {
            "id": rounds,
            "usage": round_state["usage"],
            "budget": round_state["plan"]["budget"],
            "reason": round_state["stop_reason"],
        }
        audit_bundle(rounds)
        check("100 model requests and actions complete; the 101st request is never made")

        exported, _, _ = audit_bundle(completed[1])
        (exported / "sources.json").write_text("[]")
        try:
            replay(exported)
        except Exception:
            check("Offline audit rejects altered export bytes")
        else:
            raise AssertionError("Tampered export accepted")
        db = sqlite3.connect(root / "runtime/genesis.sqlite3")
        digest = db.execute(
            "SELECT hash FROM investigations WHERE id=?", (completed[0],)
        ).fetchone()[0]
        db.execute("UPDATE investigations SET hash='tampered' WHERE id=?", (completed[0],))
        db.commit()
        request(f"/api/investigations/{completed[0]}/bundle", expected=409)
        db.execute("UPDATE investigations SET hash=? WHERE id=?", (digest, completed[0]))
        db.commit()
        db.close()
        audit_bundle(completed[0])
        check("Server export rejects damaged ledger head; owned fixture restored")
        report["ui_investigation"] = completed[0]
        report["medical_ui_investigation"] = medical_id
        if args.ui:
            subprocess.run(
                [
                    str(ROOT / ".venv/bin/python"),
                    "scripts/investigation_ui_smoke.py",
                    "--url",
                    base,
                    "--fixture",
                    completed[0],
                    "--medical-fixture",
                    medical_id,
                    "--long-fixture",
                    long_id,
                    "--fixture-root",
                    str(root),
                ],
                cwd=ROOT,
                check=True,
            )
        report["passed"] = True
    finally:
        Provider.release.set()
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        provider.shutdown()
        log.close()
        report["finished_at"] = datetime.now(UTC).isoformat()
        output = ROOT / "docs/evidence" / ("investigation-scripted-" + stamp + ".json")
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        print("Evidence written to " + str(output), flush=True)


if __name__ == "__main__":
    main()
