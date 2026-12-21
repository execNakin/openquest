#!/usr/bin/env python3
"""Check the actual local Chromium UI at desktop and mobile viewport sizes."""

import argparse
import json
import os
import subprocess
import urllib.request
from datetime import UTC, datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    parser.add_argument("--session", default="genesis-med-e43493298270")
    parser.add_argument("--live-run")
    parser.add_argument(
        "--scripted-provider",
        action="store_true",
        help="Explicitly label isolated scripted-provider UI evidence; never real AI acceptance",
    )
    args = parser.parse_args()
    with urllib.request.urlopen(args.url + "/api/system", timeout=10) as response:
        system = json.load(response)
    if args.scripted_provider:
        assert system["llm_model"] == "scripted-test-provider", system
    else:
        assert system["llm_model"] != "scripted-test-provider", (
            "A scripted provider requires the explicit --scripted-provider label"
        )
    if not args.live_run:
        with urllib.request.urlopen(args.url + "/api/runs", timeout=10) as response:
            runs = json.load(response)["runs"]
        candidates = [
            run
            for run in runs
            if run["status"] == "completed"
            and run["plan"].get("execution") == "planner_workers_v1"
            and run["plan"].get("mode") == "live"
        ]
        assert candidates, "Complete a genuine live agent run or pass --live-run explicitly"
        args.live_run = candidates[0]["id"]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    evidence = Path("docs/evidence") / ("agent-loop-ui-" + stamp)
    evidence.mkdir(parents=True, exist_ok=True)
    downloads = Path("runtime/ui-downloads") / stamp
    downloads.mkdir(parents=True, exist_ok=True)
    checks, screenshots = [], []

    def browser(*commands):
        process = subprocess.run(
            ["agent-browser", "--session", args.session, "--json", *commands],
            text=True,
            capture_output=True,
            env={**os.environ, "AGENT_BROWSER_DEFAULT_TIMEOUT": "60000"},
            timeout=70,
        )
        assert process.returncode == 0, (commands, process.stdout, process.stderr)
        output = json.loads(process.stdout)
        assert output["success"], output
        return output["data"]

    def evaluate(code):
        return browser("eval", code)["result"]

    def check(name, expression):
        passed = evaluate(expression)
        assert passed, name
        checks.append(name)
        print("PASS " + name, flush=True)

    def fits():
        check("Page fits viewport", "document.documentElement.scrollWidth <= innerWidth")

    def capture(name, selector=None):
        if selector:
            evaluate(
                "(() => {const target = document.querySelector(" + json.dumps(selector) + "); "
                "window.scrollTo(0, scrollY + target.getBoundingClientRect().top - "
                "(innerWidth <= 600 ? 79 : 24)); return true;})()"
            )
        browser("screenshot", str(evidence / (name + ".png")))
        screenshots.append(name + ".png")

    browser("set", "viewport", "1440", "1000")
    browser("open", args.url + "/legacy.html?ui=" + stamp + "#run/" + args.live_run)
    browser("select", "#ui-language", "en")
    browser("click", ".detail-choice [data-detail-mode=advanced]")
    browser(
        "wait",
        "--fn",
        "document.querySelector('.execution-title')?.textContent.includes('model calls')",
    )
    check(
        "Agent execution and worker record rendered",
        "document.getElementById('results-area').innerText.includes('Agent execution record') && "
        "document.getElementById('results-area').innerText.includes('Model-directed analysis') && "
        "document.querySelectorAll('.worker-session').length === 5",
    )
    check(
        "Separate question and planner direction are visible",
        "document.querySelectorAll('.agent-message').length >= 2 && "
        "document.getElementById('agent-messages').innerText.includes('Research assistant') && "
        "document.getElementById('agent-messages').innerText.includes('Direction to planner')",
    )
    fits()
    capture("desktop-live-results", ".result-banner")
    browser("fill", "#gene-search", "NO_SUCH_GENE")
    check(
        "Gene filter empty state",
        "document.getElementById('gene-rows').innerText.includes('No gene matches')",
    )
    browser("fill", "#gene-search", "POSTN")
    browser("click", '[data-select-gene="POSTN"]')
    check(
        "Gene filter and holdout selection",
        "document.querySelector('.gene-name').textContent === 'POSTN' && "
        "document.getElementById('gene-rows').querySelectorAll('tr').length === 1",
    )
    browser("fill", "#gene-search", "")
    browser("click", '[data-sort="effect"]')
    check(
        "Effect sorting",
        "(() => {const rows=[...document.querySelectorAll('#gene-rows tr')]; "
        "const groups=new Map(); for(const r of rows){const key="
        "r.lastElementChild.textContent === 'Not selected'; "
        "groups.set(key,[...(groups.get(key)||[]),Number(r.children[1].textContent)]);} "
        "return rows.length>1 && [...groups.values()].every(xs=>"
        "xs.every((x,i)=>i===0 || xs[i-1]<=x));})()",
    )
    capture("desktop-gene-evidence", "#gene-detail")
    browser(
        "download",
        f'a[href="/api/runs/{args.live_run}/bundle"]',
        str(downloads / "desktop-live.zip"),
    )
    browser(
        "download",
        f'a[href="/api/runs/{args.live_run}/report"]',
        str(downloads / "desktop-report.md"),
    )
    check("No experiment error banner", "document.getElementById('notice').hidden")
    capture("desktop-agent-record", "#results-area > .prose")
    browser("click", ".worker-session:first-of-type > summary")
    check("Worker plan expands", "document.querySelector('.worker-session').open")
    capture("desktop-agent-plan", "#execution-area")
    browser("set", "viewport", "390", "844")
    fits()
    capture("mobile-agent-plan", "#execution-area")
    capture("mobile-agent-messages", "#conversation-area")
    check(
        "Completed run questions remain available and directions are disabled",
        "!document.getElementById('agent-message').disabled && "
        "document.querySelector('#message-kind [value=steer]').disabled",
    )
    browser("set", "viewport", "1440", "1000")

    browser("click", '[data-view="sources"]')
    browser("wait", "--fn", "!document.getElementById('view-sources').hidden")
    browser("snapshot", "-i")
    browser("click", "#saved-literature")
    browser("wait", "--fn", "document.querySelectorAll('.literature-record').length === 4")
    check(
        "Saved example is explicitly labeled",
        "document.getElementById('literature-result').innerText.includes("
        "'Saved example · no new API call')",
    )
    browser("select", "#record-filter", "article")
    check(
        "Article filter",
        "document.querySelectorAll('.literature-record').length === 1 && "
        "document.querySelector('.literature-record h3').innerText.includes('limma')",
    )
    browser("click", ".literature-record:first-child .record-details > summary")
    check(
        "Article provenance and original DOI lookup",
        "document.querySelector('.record-details').open && "
        "document.querySelector('.literature-record').innerText.includes('Record provenance') && "
        "document.querySelector('.literature-record').innerText.includes('10.1093/nar/gkv007')",
    )
    capture("desktop-literature-provenance", ".literature-record:first-child")
    browser("select", "#record-filter", "trial")
    check("Trial filter", "document.querySelectorAll('.literature-record').length === 3")
    browser("fill", "#lit-condition-aliases", "bronchial asthma")
    browser("click", "#preview-literature")
    browser("wait", "#run-literature")
    check(
        "Exact editable query preview",
        "document.getElementById('literature-preview').innerText.includes('bronchial asthma') && "
        "document.getElementById('literature-preview').innerText.includes('Europe PMC') && "
        "document.getElementById('literature-preview').innerText.includes('ClinicalTrials.gov')",
    )
    capture("desktop-literature-queries", "#literature-preview")
    browser("fill", "#lit-condition-aliases", "")
    check(
        "Editing invalidates reviewed plan", "document.getElementById('literature-preview').hidden"
    )
    browser("click", "#preview-literature")
    browser("wait", "#run-literature")
    browser("click", "#run-literature")
    browser(
        "wait",
        "--fn",
        "location.hash.startsWith('#search/') && !!document.querySelector("
        "'a[href=\"/api/literature/searches/' + location.hash.slice(8) + '/download\"]')",
    )
    search_id = evaluate("location.hash.slice(8)")
    check("Live search launched from reviewed queries", "location.hash.startsWith('#search/')")
    check(
        "Persisted search coverage",
        "document.querySelector('.provider-status').textContent.includes('PubMed') && "
        "document.getElementById('literature-result').innerText.includes('Partial coverage')",
    )
    browser("click", ".search-history > summary")
    check(
        "Literature history links to persisted search",
        f"!!document.querySelector('.literature-history-row a[href=\"#search/{search_id}\"]')",
    )
    browser(
        "download",
        f'a[href="/api/literature/searches/{search_id}/download"]',
        str(downloads / "desktop-search.json"),
    )

    browser("click", '[data-view="workbench"]')
    browser("wait", "--fn", "!document.getElementById('view-workbench').hidden")
    browser("click", "#new-experiment")
    browser("wait", "--fn", "!document.getElementById('setup-area').hidden")
    browser("select", "#mode", "offline")
    browser("select", "#scenario", "signal")
    fits()
    capture("desktop-setup", "#setup-area")
    browser("click", "#prepare-button")
    browser("wait", "#approve-consent")
    check(
        "Desktop approval requires explicit consent",
        "document.getElementById('approve-button').disabled",
    )
    fits()
    capture("desktop-approval", "#approval-area")
    desktop_run_id = evaluate("location.hash.slice(5)")
    browser("check", "#approve-consent")
    browser("click", "#approve-button")
    browser(
        "wait",
        "--fn",
        "!document.getElementById('results-area').hidden && "
        "document.querySelector('.result-banner h2')?.textContent.includes('10 of 10')",
    )
    check(
        "Desktop experiment completed with offline label",
        "document.querySelector('.execution-title').innerText.includes("
        "'Fixed steps · computed statistics · no AI')",
    )
    fits()
    capture("desktop-experiment-results", ".result-banner")
    browser(
        "download",
        f'a[href="/api/runs/{desktop_run_id}/bundle"]',
        str(downloads / "desktop-evidence.zip"),
    )
    browser(
        "download",
        f'a[href="/api/runs/{desktop_run_id}/report"]',
        str(downloads / "desktop-offline-report.md"),
    )
    browser("open", args.url + "/legacy.html#search/" + search_id)
    browser("wait", "#record-filter")
    fits()
    capture("desktop-literature-results", "#literature-result > .result-banner")

    browser("set", "viewport", "390", "844")
    fits()
    capture("mobile-literature-results", "#literature-result > .result-banner")
    browser("click", ".literature-record:first-child .record-details > summary")
    check(
        "Mobile source text and provenance",
        "document.querySelector('.record-details').open && "
        "document.querySelector('.record-details').innerText.includes('Record provenance')",
    )
    fits()
    capture("mobile-literature-provenance", ".literature-record:first-child .record-details")
    browser(
        "download",
        f'a[href="/api/literature/searches/{search_id}/download"]',
        str(downloads / "mobile-search.json"),
    )
    browser("click", "#preview-literature")
    browser("wait", "#run-literature")
    fits()
    capture("mobile-literature-queries", "#literature-preview")

    browser("click", '[data-view="workbench"]')
    browser("wait", "--fn", "!document.getElementById('view-workbench').hidden")
    if evaluate("!document.getElementById('new-experiment').hidden"):
        browser("click", "#new-experiment")
    browser("wait", "--fn", "!document.getElementById('setup-area').hidden")
    browser("select", "#mode", "offline")
    browser("select", "#scenario", "signal")
    check(
        "Mobile setup labels and offline mode",
        "document.getElementById('mode').value === 'offline' && "
        "!document.getElementById('setup-area').hidden",
    )
    fits()
    capture("mobile-setup", "#setup-area")
    browser("click", "#prepare-button")
    browser("wait", "#approve-consent")
    check(
        "Approval requires explicit consent", "document.getElementById('approve-button').disabled"
    )
    fits()
    capture("mobile-approval", "#approval-area")
    mobile_run_id = evaluate("location.hash.slice(5)")
    browser("check", "#approve-consent")
    browser("click", "#approve-button")
    browser(
        "wait",
        "--fn",
        "document.querySelector('.result-banner h2')?.textContent.includes('10 of 10')",
    )
    check(
        "Mobile experiment completed with offline label",
        "document.querySelector('.execution-title').innerText.includes("
        "'Fixed steps · computed statistics · no AI')",
    )
    fits()
    capture("mobile-experiment-results", ".result-banner")
    browser("fill", "#gene-search", "POSTN")
    browser("click", '[data-select-gene="POSTN"]')
    check(
        "Mobile gene evidence selection",
        "document.querySelector('.gene-name').textContent === 'POSTN'",
    )
    capture("mobile-gene-evidence", "#gene-detail")
    browser(
        "download",
        f'a[href="/api/runs/{mobile_run_id}/bundle"]',
        str(downloads / "mobile-evidence.zip"),
    )
    browser(
        "download",
        f'a[href="/api/runs/{mobile_run_id}/report"]',
        str(downloads / "mobile-report.md"),
    )
    browser("click", '[data-view="runs"]')
    browser("wait", "--fn", "!document.getElementById('view-runs').hidden")
    browser("wait", f'a[href="#run/{mobile_run_id}"]')
    fits()
    capture("mobile-experiment-history", "#history-list")
    browser("click", f'a[href="#run/{mobile_run_id}"]')
    browser("wait", "--fn", "!document.getElementById('results-area').hidden")
    check("History reopens completed record", f"location.hash === '#run/{mobile_run_id}'")
    browser("click", '[data-view="method"]')
    browser("wait", "--fn", "!document.getElementById('view-method').hidden")
    fits()
    capture("mobile-protocol", "#view-method")

    errors = browser("errors")
    assert not errors.get("errors"), errors
    output = {
        "at": datetime.now(UTC).isoformat(),
        "passed": True,
        "browser": "agent-browser / Chromium",
        "viewports": [{"width": 1440, "height": 1000}, {"width": 390, "height": 844}],
        "live_run_id": args.live_run,
        "provider": "scripted test fixture, no real AI"
        if args.scripted_provider
        else "configured live provider",
        "desktop_run_id": desktop_run_id,
        "mobile_run_id": mobile_run_id,
        "search_id": search_id,
        "checks": checks,
        "screenshots": screenshots,
        "downloads": [
            {"path": str(path), "bytes": path.stat().st_size}
            for path in sorted(downloads.iterdir())
            if path.is_file()
        ],
        "browser_errors": errors,
        "limits": [
            "Viewport emulation in desktop Chromium; not a physical phone.",
            "No participant feedback or usability study was performed.",
        ],
    }
    destination = evidence / "ui-smoke.json"
    destination.write_text(json.dumps(output, indent=2) + "\n")
    print("Evidence written to " + str(destination), flush=True)


if __name__ == "__main__":
    main()
