#!/usr/bin/env python3
"""Run a genuine general-research investigation and audit its saved evidence and export."""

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

from genesis_science.investigation_replay import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    parser.add_argument("--topic", default="Passive radiative cooling materials for buildings")
    parser.add_argument("--query", default="radiative cooling materials")
    parser.add_argument("--full-text", action="store_true")
    parser.add_argument("--research-mode", choices=["general", "medical"], default="general")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--recover-investigation",
        help="Explicitly recover and start one stopped investigation within its unchanged budget",
    )
    mode.add_argument(
        "--audit-investigation",
        help="Audit an existing stopped investigation without starting work",
    )
    args = parser.parse_args()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = Path("docs/evidence") / ("investigation-live-" + stamp + ".json")
    destination = Path("runtime") / ("investigation-live-export-" + stamp)
    evidence = {
        "at": datetime.now(UTC).isoformat(),
        "passed": False,
        "scope": "Genuine model and public retrieval; no fixture or offline substitution",
        "topic": args.topic,
        "research_mode": args.research_mode,
        "require_full_text": args.full_text,
    }
    identity = args.recover_investigation or args.audit_investigation
    previous_state = None

    def request(path, body=None):
        req = urllib.request.Request(
            args.url + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read()
        return raw if path.endswith(("/bundle", "/report")) else json.loads(raw)

    def detail():
        return request("/api/investigations/" + identity)

    try:
        system = request("/api/system")
        assert system["llm_configured"] and "scripted" not in system["llm_model"]
        evidence["configured_model"] = system["llm_model"]
        constraints = (
            "Use anonymous public research sources. Compare reported conditions and limitations. "
            "Try opening a relevant PMC source with open_source and read its saved paragraphs "
            "before developing evidence. Cite an exact paragraph if eligible full text "
            "is available; "
            "otherwise state the access limitation. Never infer inaccessible results. "
            "Develop two distinct speculative ideas and one measurable proposal, "
            "then write the five-section sourced report with preliminary novelty and explicit gaps."
        )
        if identity:
            value = detail()
            previous_state = value["investigation"]["state"]
            assert previous_state["status"] != "running", "Existing investigation is still active"
            evidence["topic"] = previous_state["brief"]["topic"]
            if args.recover_investigation:
                before = value["investigation"]
                evidence["recovered_from"] = {
                    "revision": before["revision"],
                    "status": previous_state["status"],
                    "stop_reason": previous_state["stop_reason"],
                    "usage": previous_state["usage"],
                }
                value = request(
                    f"/api/investigations/{identity}/recover",
                    {"revision": before["revision"]},
                )
                recovered = value["investigation"]["state"]
                assert recovered["status"] == "ready"
                assert recovered["usage"] == previous_state["usage"] | {
                    "recoveries": previous_state["usage"]["recoveries"] + 1
                }
                for key in ("plan", "sources", "searches", "documents", "evidence", "ideas"):
                    assert recovered[key] == previous_state[key], key
            else:
                evidence["audit_only"] = True
        else:
            value = request(
                "/api/investigations",
                {
                    "topic": args.topic,
                    "research_mode": args.research_mode,
                    "goal": (
                        "Compare evidence and develop a feasible, falsifiable research proposal"
                    ),
                    "audience": "Students and research educators",
                    "constraints": constraints,
                    "deliverables": (
                        "Evidence map, alternative ideas, testable proposal and sourced report"
                    ),
                },
            )
            identity = value["investigation"]["id"]
            plan = value["investigation"]["state"]["plan"]
            plan["branches"][0].update(
                provider="europe_pmc",
                query=args.query,
                purpose="Find relevant abstracts and eligible PMC articles",
            )
            plan["branches"][1].update(
                provider="europe_pmc" if args.research_mode == "medical" else "crossref",
                query=args.query + " limitations",
                purpose="Compare broader scholarly metadata and limitations",
            )
            if args.research_mode == "medical":
                plan["branches"][2].update(query=args.query)
            value = request(
                f"/api/investigations/{identity}/actions",
                {
                    "revision": value["investigation"]["revision"],
                    "tool": "revise_plan",
                    "arguments": plan,
                },
            )
        evidence["investigation_id"] = identity
        plan = value["investigation"]["state"]["plan"]
        if not args.audit_investigation:
            request(
                f"/api/investigations/{identity}/start",
                {
                    "revision": value["investigation"]["revision"],
                },
            )
        remaining_seconds = (
            plan["budget"]["seconds"] - value["investigation"]["state"]["usage"]["elapsed_seconds"]
        )
        deadline = time.monotonic() + max(0, remaining_seconds) + 75
        previous = None
        while time.monotonic() < deadline:
            value = detail()
            state = value["investigation"]["state"]
            progress = (
                state["status"],
                state["usage"]["model_calls"],
                len(state["searches"]),
                len(state["evidence"]),
                len(state["ideas"]),
            )
            if progress != previous:
                print("Live research status/calls/searches/evidence/ideas:", progress, flush=True)
                previous = progress
            if state["status"] != "running":
                break
            time.sleep(1)
        else:
            request(f"/api/investigations/{identity}/stop", {})
            raise AssertionError("Live acceptance deadline; explicit stop requested")

        history = request(f"/api/investigations/{identity}/history")
        evidence.update(
            state=state,
            coverage=value["coverage"],
            citation_audit=value["citation_audit"],
            history=history,
        )
        if previous_state:
            assert state["plan"]["budget"] == previous_state["plan"]["budget"]
            assert all(state["usage"][key] >= used for key, used in previous_state["usage"].items())
            for key in ("sources", "searches", "documents", "exclusions"):
                assert state[key][: len(previous_state[key])] == previous_state[key], key
        destination.mkdir(parents=True)
        bundle = request(f"/api/investigations/{identity}/bundle")
        (destination / "research.zip").write_bytes(bundle)
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            assert archive.testzip() is None
            assert all(Path(name).name == name for name in archive.namelist())
            archive.extractall(destination / "bundle")
        evidence["bundle_sha256"] = hashlib.sha256(bundle).hexdigest()
        evidence["export"] = str(destination)
        evidence["audit"] = replay(destination / "bundle")
        responses = [
            row["observation"] for row in history["history"] if row["action"] == "model_response"
        ]
        evidence["provider_calls"] = [r["provider"] for r in responses]
        assert responses and all(r["provider"]["llm_used"] for r in responses)
        assert any(
            row["actor"] in ("model", "system") and row["action"] == "search_reserved"
            for row in history["history"]
        )
        full_text = {
            d["record_id"]
            for d in state["documents"]
            if d["access_level"] == "full_text" and d.get("passages")
        }
        paragraph_evidence = [
            e["id"]
            for e in state["evidence"]
            if e["source_id"] in full_text and e["locator"] not in {"title", "abstract"}
        ]
        report_citations = {
            citation
            for section in (state.get("report") or {}).get("sections", [])
            for citation in section["citations"]
        }
        cited_paragraphs = sorted(report_citations.intersection(paragraph_evidence))
        evidence.update(
            full_text_sources=sorted(full_text),
            paragraph_evidence=paragraph_evidence,
            report_cited_paragraph_evidence=cited_paragraphs,
        )
        assert state["status"] == "completed", state["stop_reason"]
        assert value["coverage"]["criteria_met"] and value["citation_audit"]["valid"]
        if state["brief"].get("research_mode") == "medical":
            assert value["medical_review_check"]["current"]
            assert evidence["audit"]["medical_review_current"]
            assert len(state["medical_review"]["review"]["appraisals"]) == len(state["evidence"])
            roles = {r["provider"].get("research_role") for r in responses}
            assert {"ARCHIVIST", "HYPOTHESIS", "NEMESIS", "REPORTER"}.issubset(roles), roles
            assert sum(i["selected"] for i in state["ideas"]) == 1
            evidence["medical_review_check"] = value["medical_review_check"]
            evidence["recorded_model_roles"] = sorted(roles)
        assert len(state["ideas"]) >= 2 and any(
            i["selected"] and i["proposal"] for i in state["ideas"]
        )
        assert (
            request(f"/api/investigations/{identity}/report")
            == (destination / "bundle/report.md").read_bytes()
        )
        if args.full_text:
            assert cited_paragraphs, "No genuine saved full-text paragraph is cited in the report"
            assert any(
                row["actor"] == "model" and row["action"] == "open_reserved"
                for row in history["history"]
            ), "No model-directed article opening was recorded"
        evidence["passed"] = True
    except Exception as error:
        evidence["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        evidence["finished_at"] = datetime.now(UTC).isoformat()
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
        print("Live evidence written to " + str(output), flush=True)


if __name__ == "__main__":
    main()
