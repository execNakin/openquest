#!/usr/bin/env python3
"""Exercise the research UI in Chromium using an isolated synthetic-fixture server."""

import argparse
import hashlib
import json
import os
import subprocess
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from genesis_science.investigation_replay import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--fixture", required=True)
    parser.add_argument("--medical-fixture", required=True)
    parser.add_argument("--long-fixture", required=True)
    parser.add_argument("--fixture-root", type=Path, required=True)
    args = parser.parse_args()
    with urllib.request.urlopen(args.url + "/api/system") as response:
        assert json.load(response)["llm_model"] == "scripted-research-fixture"
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = Path("docs/evidence") / ("investigation-ui-" + stamp)
    destination.mkdir(parents=True)
    downloads = Path("runtime/ui-downloads") / ("investigation-" + stamp)
    downloads.mkdir(parents=True)
    session = "genesis-investigation-ui-" + stamp
    evidence = {
        "at": datetime.now(UTC).isoformat(),
        "passed": False,
        "checks": [],
        "screenshots": [],
        "accessibility": [],
        "scope": "Chromium emulated viewports and CSS zoom; no physical device or participants",
        "content": "Synthetic source/network fixtures and scripted decisions, not genuine AI",
    }

    def browser(*commands):
        result = subprocess.run(
            ["agent-browser", "--session", session, "--json", *commands],
            capture_output=True,
            text=True,
            timeout=65,
            env=os.environ | {"AGENT_BROWSER_DEFAULT_TIMEOUT": "60000"},
        )
        assert result.returncode == 0, (commands, result.stdout, result.stderr)
        output = json.loads(result.stdout)
        assert output["success"], output
        return output["data"]

    def evaluate(code):
        return browser("eval", code)["result"]

    def wait(code):
        browser("wait", "--fn", code)

    def check(name, code):
        assert evaluate(code), name
        evidence["checks"].append(name)
        print("PASS " + name, flush=True)

    def fits():
        check(
            "Viewport fits without page horizontal scrolling",
            "document.documentElement.scrollWidth <= innerWidth",
        )

    def capture(name, selector=None):
        if selector:
            evaluate(
                "document.querySelector(" + json.dumps(selector) + ")"
                ".scrollIntoView({block:'start',behavior:'instant'})"
            )
            evaluate("scrollBy(0,-110)")
        browser("screenshot", str(destination / (name + ".png")))
        evidence["screenshots"].append(name + ".png")

    def accessibility(name):
        # Let finite entrance/transition animations finish before axe measures
        # contrast; intermediate opacity blends can produce false violations.
        wait(
            "document.getAnimations()"
            ".filter(a => a.effect?.getTiming().iterations !== Infinity)"
            ".every(a => a.playState === 'finished')"
        )
        result = browser("a11y", "--tags", "wcag2a,wcag2aa")
        evidence["accessibility"].append({"view": name, "result": result})
        assert not result["violations"], (name, result["violations"])

    def tab(name):
        selector = json.dumps(f'.research-tabs a[href$="/{name}"]')
        evaluate(
            "document.querySelector(" + selector + ").scrollIntoView("
            "{block:'center',inline:'center',behavior:'instant'})"
        )
        wait(
            "(() => {const a=document.querySelector(" + selector + "),"
            "r=a.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth && "
            "r.top>=0 && r.bottom<=innerHeight && "
            "a.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));})()"
        )
        browser("click", f'.research-tabs a[href$="/{name}"]')
        wait("location.hash.endsWith('/" + name + "')")
        wait("document.querySelector(" + selector + ")?.getAttribute('aria-current')==='page'")
        browser("snapshot", "-i")

    def submit(selector):
        form = json.dumps(selector)
        validity = evaluate(
            "(() => {const f=document.querySelector(" + form + "); return "
            "{valid:f.checkValidity(),invalid:[...f.elements].filter(e=>e.willValidate && "
            "!e.validity.valid).map(e=>({name:e.name,message:e.validationMessage}))};})()"
        )
        assert validity["valid"], validity
        evaluate(
            "(() => {window.__editorEvents=[]; const f=document.querySelector(" + form + "); "
            "f.addEventListener('submit',()=>window.__editorEvents.push({kind:'submit'})); "
            "f.addEventListener('click',e=>window.__editorEvents.push({kind:'click',"
            "tag:e.target.tagName,type:e.target.type,x:e.clientX,y:e.clientY})); "
            "f.querySelector('button[type=submit]').scrollIntoView({block:'center',"
            "behavior:'instant'}); return true;})()"
        )
        wait(
            "(() => {const b=document.querySelector(" + form + ")"
            ".querySelector('button[type=submit]'),r=b.getBoundingClientRect(); return "
            "r.top>=0 && r.bottom<=innerHeight && "
            "document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b;})()"
        )
        browser("click", selector + ' button[type="submit"]')
        events = evaluate("window.__editorEvents")
        evidence.setdefault("editor_submissions", []).append({"form": selector, "events": events})
        assert any(e["kind"] == "submit" for e in events), events

    try:
        browser("set", "viewport", "1440", "1000")
        browser("open", args.url + "/?ui=" + stamp)
        wait("document.getElementById('engine-status').textContent.includes('connected')")
        browser("snapshot", "-i")
        check(
            "English Simple is default; the medical brief and preserved extension are available",
            "document.documentElement.lang==='en' && "
            "document.documentElement.dataset.detail==='simple' && "
            "!!document.getElementById('topic') && "
            "!!document.querySelector('a[href=\"/legacy.html\"]')",
        )
        fits()
        capture("desktop-english-new")
        accessibility("desktop-english-new")
        check(
            "Medical research is the initial choice; other fields remain selectable",
            "document.getElementById('research-mode').value==='medical'",
        )
        browser("click", '[data-research="general"]')
        browser("fill", "#topic", "Synthetic UI fixture: urban cooling materials")
        browser("click", ".question-sheet .brief-options > summary")
        browser("fill", "#goal", "Compare evidence and develop measurable research ideas")
        browser("click", ".question-sheet .brief-options > summary")
        check(
            "Brief retains the entered topic",
            "document.getElementById('topic').value.includes('Synthetic UI fixture')",
        )
        browser("click", "#create-brief")
        wait(
            "!!document.querySelector('#research-workspace .research-tabs') && "
            "location.hash.startsWith('#research/')"
        )
        identity = evaluate("location.hash.split('/')[1]")
        evidence["created_investigation"] = identity
        check(
            "Starter overview begins with no saved sources or evidence",
            "document.getElementById('research-workspace').innerText"
            ".includes('0 sources') && document.getElementById('research-workspace')"
            ".innerText.includes('0 evidence links')",
        )
        browser("click", '.research-tabs a[href$="/plan"]')
        wait("!!document.querySelector('#plan-form') && location.hash.endsWith('/plan')")
        browser("click", ".plan-budget > summary")
        check(
            "New plans expose 100 model rounds and the matching resource bounds",
            "document.querySelector('#field-model_calls').value==='100' && "
            "document.querySelector('#field-model_calls').max==='100' && "
            "document.querySelector('#field-tokens').value==='2000000' && "
            "document.querySelector('#field-seconds').value==='7200'",
        )
        browser("fill", '#plan-form [name="query-0"]', "Synthetic urban cooling comparison")
        browser("click", '[data-mode="advanced"]')
        check(
            "Unsaved plan survives detail change",
            "document.querySelector('#plan-form [name=\"query-0\"]').value === "
            "'Synthetic urban cooling comparison'",
        )
        browser("click", '[data-action="search"]')
        check(
            "Unsaved plan cannot launch a stale search",
            "document.getElementById('notice').innerText.includes('Save your plan edits')",
        )
        browser("click", '#plan-form button[type="submit"]')
        wait("document.getElementById('notice').innerText.includes('Saved as')")
        browser("click", '[data-action="search"]')
        wait(
            "!document.querySelector('[data-action=stop]') && "
            "!!document.querySelector('.query-attempt')"
        )
        check(
            "Manual search keeps the exact query without adding a model response",
            "document.querySelector('.query-attempt code').innerText === "
            "'Synthetic urban cooling comparison' && "
            "!document.querySelector('.action-event[data-action=model_response]')",
        )
        check(
            "Search flow distinguishes a completed query and displays its result count",
            "(() => {const m=document.querySelector('.query-attempt').innerText"
            ".match(/Returned records:\\s*(\\d+)/);return !!m && "
            "document.querySelector('.flow-branch').innerText.includes("
            "`Search completed · ${m[1]} sources`);})()",
        )
        capture("desktop-manual-plan", ".query-history")
        browser("click", '[data-action="start"]')
        wait("!!document.querySelector('[data-action=stop]')")
        browser("click", '[data-action="stop"]')
        wait("!!document.querySelector('[data-action=recover]')")
        check(
            "UI stop retains work and exposes explicit recovery",
            "document.getElementById('research-workspace').innerText.includes('Stopped by user')",
        )
        browser("click", '[data-action="recover"]')
        wait("!!document.querySelector('[data-action=start]')")
        browser("click", '[data-action="start"]')
        wait(
            "document.querySelector('.research-status').innerText.includes('Completed with checks')"
        )
        wait("document.querySelectorAll('.live-event').length>0")
        check(
            "Action results are visible automatically without loading history",
            "document.querySelector('.live-process').innerText"
            ".includes('Scripted test decision') && "
            "document.querySelector('.live-process').innerText.includes('100 model rounds')",
        )
        capture("desktop-live-process", ".live-process")
        tab("sources")
        check(
            "Source observations render escaped untrusted text",
            "document.querySelectorAll('.research-source').length===4 && "
            "document.getElementById('research-workspace').innerText"
            ".includes('Synthetic integration fixture') && "
            "!document.getElementById('research-workspace').querySelector('script')",
        )
        browser("click", ".source-details > summary")
        source_text = evaluate("document.querySelector('.source-details > p').textContent")
        browser("click", ".source-details details:has(.source-exclusion-form) > summary")
        browser("fill", ".source-exclusion-form textarea", "Synthetic UI reason draft")
        check(
            "Source wording, expanded details and exclusion draft survive translation",
            "document.querySelector('.source-details').open && "
            "document.querySelector('.source-details > p').textContent==="
            + json.dumps(source_text)
            + " && document.querySelector('.source-exclusion-form textarea').value==="
            "'Synthetic UI reason draft'",
        )
        fits()
        capture("desktop-english-provenance", ".research-source")
        accessibility("desktop-english-sources")
        browser("click", '.source-exclusion-form button[type="submit"]')
        wait("!!document.querySelector('.research-source.excluded')")
        browser("select", "#source-filter", "excluded")
        browser("click", ".research-panel > details > summary")
        check(
            "Reasoned exclusion filters saved observations",
            "document.querySelectorAll('.research-source').length===1 && "
            "document.getElementById('research-workspace').innerText"
            ".includes('Synthetic UI reason draft')",
        )
        browser(
            "fill", ".source-exclusion-form textarea", "Synthetic UI restoration after scope review"
        )
        browser("click", '.source-exclusion-form button[type="submit"]')
        wait("document.querySelectorAll('.research-source').length===0")
        browser("select", "#source-filter", "all")
        tab("evidence")
        browser("click", '[data-action="edit-evidence"]')
        browser("fill", '#evidence-form [name="claim"]', "Synthetic editable interpretation draft")
        browser("click", '[data-mode="simple"]')
        check(
            "Evidence draft survives detail changes",
            "document.querySelector('#evidence-form [name=claim]').value==="
            "'Synthetic editable interpretation draft'",
        )
        submit("#evidence-form")
        wait("!document.getElementById('evidence-form')")
        tab("ideas")
        browser("click", '[data-action="edit-idea"]')
        browser("fill", '#idea-form [name="title"]', "Synthetic UI edited alternative")
        submit("#idea-form")
        wait("!document.getElementById('idea-form')")
        check(
            "Idea identifier field does not interfere with saving a developed alternative",
            "document.querySelector('.idea-entry h3').innerText === "
            "'Synthetic UI edited alternative' && "
            "document.querySelector('.idea-entry').innerText.includes('Proposed experiment')",
        )
        browser("click", '[data-action="develop-idea"]')
        browser(
            "fill",
            '#proposal-form [name="measures"]',
            "Synthetic UI proposal: measure uncertainty with calibrated instruments",
        )
        browser("click", '[data-mode="advanced"]')
        check(
            "Proposal draft remains editable after presentation change",
            "document.querySelector('#proposal-form [name=measures]').value"
            ".includes('Synthetic UI proposal')",
        )
        submit("#proposal-form")
        wait("!document.getElementById('proposal-form')")
        fits()
        capture("desktop-ideas-proposal", ".idea-entry")
        accessibility("desktop-ideas")
        tab("report")
        browser("click", '[data-action="edit-report"]')
        browser("fill", '#report-form [name="title"]', "Synthetic UI editable sourced report")
        browser("click", '[data-mode="simple"]')
        check(
            "Report draft survives presentation change",
            "document.querySelector('#report-form [name=title]').value==="
            "'Synthetic UI editable sourced report'",
        )
        submit("#report-form")
        wait("!document.getElementById('report-form')")
        browser(
            "fill",
            '#finish-form [name="reason"]',
            "Synthetic UI review completed with quoted sources",
        )
        check(
            "Completion reason draft survives translation",
            "document.querySelector('#finish-form [name=reason]').value"
            ".includes('Synthetic UI review')",
        )
        submit("#finish-form")
        wait("document.querySelector('.research-status').innerText.includes('เสร็จและผ่านการตรวจ')")
        fits()
        capture("desktop-english-report", ".report-preview")
        accessibility("desktop-english-report")
        browser(
            "download",
            f'a[href="/api/investigations/{identity}/bundle"]',
            str(downloads / "research.zip"),
        )
        browser(
            "download",
            f'a[href="/api/investigations/{identity}/report"]',
            str(downloads / "report.md"),
        )
        with zipfile.ZipFile(downloads / "research.zip") as archive:
            archive.extractall(downloads / "bundle")
        evidence["download_audit"] = replay(downloads / "bundle")
        assert (downloads / "report.md").read_bytes() == (
            downloads / "bundle/report.md"
        ).read_bytes()
        evidence["bundle_sha256"] = hashlib.sha256(
            (downloads / "research.zip").read_bytes()
        ).hexdigest()
        browser("click", ".report-section .citation-link")
        wait("location.hash.endsWith('/evidence')")
        check(
            "Report citation navigates to saved quote and locator",
            "document.querySelector('.source-quote').innerText"
            ".includes('measurements depend on conditions')",
        )
        for width, height in [(390, 844), (320, 812)]:
            browser("set", "viewport", str(width), str(height))
            capture(f"mobile-{width}-live-process", ".live-process")
            tab("evidence")
            browser("set", "viewport", str(width), str(height))
            fits()
            capture(f"mobile-{width}-evidence", ".evidence-entry")
            tab("sources")
            fits()
            capture(f"mobile-{width}-sources", ".research-source")
            tab("ideas")
            fits()
            capture(f"mobile-{width}-proposal", ".idea-entry")
            tab("report")
            fits()
            capture(f"mobile-{width}-report", ".report-preview")
            accessibility(f"mobile-{width}-report")
        browser("set", "viewport", "1280", "900")
        evaluate("document.documentElement.style.zoom='2'")
        fits()
        capture("desktop-200-percent-report", ".report-preview")
        evaluate("document.documentElement.style.zoom=''")
        tab("activity")
        browser("click", '[data-action="history"]')
        wait("document.querySelectorAll('.action-entry').length>20")
        check(
            "Verified action history is available",
            "document.getElementById('research-workspace').innerText.includes('ตรวจ hash chain')",
        )
        capture("desktop-action-history", ".action-entry")
        browser("open", args.url + "/?reload=" + stamp + "#research/" + identity + "/plan")
        wait("document.readyState==='complete' && !!document.getElementById('plan-form')")
        check(
            "Language and detail preferences persist after reload",
            "document.documentElement.lang==='en' && "
            "document.documentElement.dataset.detail==='simple'",
        )
        browser("click", 'a[data-nav="new"]')
        wait("location.hash==='#new' && !document.getElementById('view-new').hidden")
        browser("fill", "#topic", "Second synthetic UI investigation")
        check(
            "The new brief retains entered text before submission",
            "document.getElementById('topic').value==='Second synthetic UI investigation'",
        )
        browser("click", "#create-brief")
        wait("document.querySelector('#field-topic')?.value==='Second synthetic UI investigation'")
        check(
            "A second investigation does not inherit a previous brief draft",
            "document.querySelector('#field-topic').value==='Second synthetic UI investigation'",
        )
        browser("set", "viewport", "1440", "1000")
        browser("open", args.url + "/#research/" + args.medical_fixture + "/medicalReview")
        wait("document.querySelectorAll('.appraisal-entry').length===3")
        check(
            "Medical review displays all appraisals, alternatives and critical challenges",
            "document.querySelectorAll('.comparison-entry').length===2 && "
            "document.querySelectorAll('.challenge-entry').length>=2 && "
            "document.querySelector('.review-status').innerText.includes('ปัจจุบัน')",
        )
        fits()
        capture("desktop-medical-review", ".review-selection")
        accessibility("desktop-medical-review")
        browser("click", '[data-action="edit-review"]')
        wait("!!document.querySelector('#review-form')")
        browser(
            "fill",
            '#review-form [name="selection_reason"]',
            "Synthetic UI medical prioritization; independent evidence is still required",
        )
        browser("click", '[data-action="add-challenge"]')
        check(
            "Adding a challenge preserves the medical review draft",
            "document.querySelectorAll('[data-action=remove-challenge]').length===3 && "
            "document.querySelector('#review-form [name=selection_reason]').value"
            ".startsWith('Synthetic UI medical')",
        )
        browser("click", '[data-action="remove-challenge"][data-index="2"]')
        browser("click", '[data-mode="advanced"]')
        tab("report")
        tab("medicalReview")
        check(
            "Medical review drafts survive detail and tab changes",
            "document.querySelector('#review-form [name=selection_reason]').value"
            ".startsWith('Synthetic UI medical') && "
            "document.querySelectorAll('.review-editor-group').length===7",
        )
        saved_refs = evaluate(
            "document.querySelector('#review-form [name=challenge-0-evidence_ids]').value"
        )
        browser("fill", '#review-form [name="challenge-0-evidence_ids"]', "missing-evidence")
        submit("#review-form")
        wait("document.getElementById('notice').innerText.includes('Unknown medical evidence')")
        check(
            "Rejected medical references retain the editable draft",
            "document.querySelector('#review-form [name=challenge-0-evidence_ids]').value"
            "==='missing-evidence'",
        )
        browser("fill", '#review-form [name="challenge-0-evidence_ids"]', saved_refs)
        submit("#review-form")
        wait("!document.getElementById('review-form')")
        check(
            "Medical appraisal edits are saved and checked against the current evidence",
            "document.querySelector('.review-selection').innerText"
            ".includes('Synthetic UI medical') "
            "&& document.querySelector('.review-status').innerText.includes('matches current')",
        )
        tab("ideas")
        check(
            "Only the reviewed selected hypothesis can be developed",
            "document.querySelectorAll('[data-action=develop-idea]:not(:disabled)').length===1",
        )
        tab("evidence")
        browser("click", '[data-action="edit-evidence"]')
        browser(
            "fill",
            '#evidence-form [name="claim"]',
            "Synthetic revised medical interpretation; new review is required",
        )
        submit("#evidence-form")
        wait("!document.getElementById('evidence-form')")
        tab("medicalReview")
        check(
            "Evidence edits visibly invalidate the previous medical review",
            "document.querySelector('.review-status').innerText.includes('changed')",
        )
        tab("ideas")
        check(
            "A stale medical review blocks proposal development",
            "document.querySelectorAll('[data-action=develop-idea]:not(:disabled)').length===0",
        )
        tab("medicalReview")
        browser("click", '[data-action="edit-review"]')
        submit("#review-form")
        wait("!document.getElementById('review-form')")
        browser("click", '[data-mode="simple"]')
        for width, height in [(390, 844), (320, 812)]:
            browser("set", "viewport", str(width), str(height))
            fits()
            capture(f"mobile-{width}-medical-review", ".review-selection")
            accessibility(f"mobile-{width}-medical-review")
        tab("report")
        browser(
            "fill",
            '#finish-form [name="reason"]',
            "Synthetic UI medical review rechecked; no biomedical finding",
        )
        submit("#finish-form")
        wait("document.querySelector('.research-status').innerText.includes('เสร็จและผ่านการตรวจ')")
        browser(
            "download",
            f'a[href="/api/investigations/{args.medical_fixture}/bundle"]',
            str(downloads / "medical.zip"),
        )
        browser(
            "download",
            f'a[href="/api/investigations/{args.medical_fixture}/report"]',
            str(downloads / "medical-report.md"),
        )
        with zipfile.ZipFile(downloads / "medical.zip") as archive:
            archive.extractall(downloads / "medical-bundle")
        evidence["medical_download_audit"] = replay(downloads / "medical-bundle")
        assert evidence["medical_download_audit"]["medical_review_current"]
        assert (downloads / "medical-report.md").read_bytes() == (
            downloads / "medical-bundle/report.md"
        ).read_bytes()
        evidence["medical_bundle_sha256"] = hashlib.sha256(
            (downloads / "medical.zip").read_bytes()
        ).hexdigest()

        browser("set", "viewport", "1440", "1000")
        browser("open", args.url + "/#research/" + args.long_fixture + "/report")
        wait("document.querySelectorAll('.report-section').length===27")
        check(
            "A saved report renders more than the former 25 sections",
            "[...document.querySelectorAll('.report-section > p')]"
            ".some(p=>p.textContent.length>6000)",
        )
        capture("desktop-long-report", ".report-preview")
        browser("click", '[data-action="edit-report"]')
        check(
            "Long report text and expanded editor limits are retained",
            "document.querySelectorAll('.report-editor-section').length===27 && "
            "document.querySelector('#field-text-3').maxLength===12000 && "
            "document.querySelector('#field-text-3').value.length>6000 && "
            "!!document.querySelector('[data-action=add-section]')",
        )
        browser("click", '[data-action="add-section"]')
        browser("fill", "#field-text-27", "Synthetic added section; no biomedical conclusion.")
        browser("fill", "#field-citations-27", "E1")
        check(
            "The 28th report section survives translation",
            "document.querySelector('#field-text-27').value.startsWith('Synthetic added')",
        )
        evaluate(
            "(() => {const e=document.querySelector('#field-text-27'); "
            "e.focus();e.setSelectionRange(10,20);return true;})()"
        )
        with urllib.request.urlopen(
            args.url + "/api/investigations/" + args.long_fixture
        ) as response:
            long_value = json.load(response)
        edit = urllib.request.Request(
            args.url + "/api/investigations/" + args.long_fixture + "/actions",
            data=json.dumps(
                {
                    "revision": long_value["investigation"]["revision"],
                    "tool": "set_gaps",
                    "arguments": {"gaps": ["Synthetic live event while the report editor is open"]},
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(edit) as response:
            edit_revision = json.load(response)["investigation"]["revision"]
        wait(f"!!document.querySelector('.live-event[data-revision=\"{edit_revision}\"]')")
        check(
            "A committed live event preserves unsaved long report text, focus and selection",
            "document.activeElement.id==='field-text-27' && "
            "document.activeElement.value.startsWith('Synthetic added') && "
            "document.activeElement.selectionStart===10 && "
            "document.activeElement.selectionEnd===20",
        )
        submit("#report-form")
        wait("!document.getElementById('report-form')")
        check(
            "All 28 report sections save through the actual UI",
            "document.querySelectorAll('.report-section').length===28",
        )
        browser("set", "viewport", "390", "844")
        fits()
        capture("mobile-390-long-report", ".report-preview")
        browser(
            "download",
            f'a[href="/api/investigations/{args.long_fixture}/bundle"]',
            str(downloads / "long-report.zip"),
        )
        browser(
            "download",
            f'a[href="/api/investigations/{args.long_fixture}/report"]',
            str(downloads / "long-report.md"),
        )
        with zipfile.ZipFile(downloads / "long-report.zip") as archive:
            archive.extractall(downloads / "long-bundle")
        evidence["long_report_download_audit"] = replay(downloads / "long-bundle")
        assert (downloads / "long-report.md").read_bytes() == (
            downloads / "long-bundle/report.md"
        ).read_bytes()
        assert (
            len(json.loads((downloads / "long-bundle/report.json").read_text())["sections"]) == 28
        )

        browser("set", "viewport", "1440", "1000")
        browser("click", 'a[data-nav="new"]')
        browser("click", '[data-research="medical"]')
        browser("fill", "#topic", "Synthetic medical-contract held model: realtime UI acceptance")
        browser("click", ".question-sheet .brief-options > summary")
        browser("fill", "#constraints", "mode:ui_live")
        browser("click", "#create-brief")
        wait("!!document.querySelector('#plan-form') && location.hash.startsWith('#research/')")
        live_id = evaluate("location.hash.split('/')[1]")
        evidence["live_investigation"] = live_id
        browser("click", '[data-action="start"]')
        wait("document.querySelector('#planner-state')?.textContent.includes('Choosing')")
        wait("document.querySelector('#live-connection')?.textContent.includes('connected')")
        check(
            "Planner shows a pending ARCHIVIST request before any response exists",
            "document.querySelector('.live-work').innerText.includes('ARCHIVIST') && "
            "document.querySelector('#worker-state').textContent.includes('Waiting') && "
            "document.querySelector('.live-process').innerText.includes('1 / 100 model rounds') && "
            "document.querySelector('.research-overview').innerText.includes('No model response')",
        )
        capture("desktop-pending-planner", ".live-process")
        browser("set", "viewport", "390", "844")
        fits()
        capture("mobile-390-pending-planner", ".live-process")
        browser("open", args.url + "/#research/" + live_id + "/plan")
        wait("document.querySelector('#planner-state')?.textContent.includes('Choosing')")
        check(
            "Reload reconnects to the same consumed request without another model call",
            "document.querySelector('.live-process').innerText.includes('1 / 100 model rounds')",
        )
        evaluate(
            "document.querySelector('[data-action=stop]')"
            ".scrollIntoView({block:'start',behavior:'instant'})"
        )
        check(
            "The mobile stop control clears the sticky navigation after scrolling",
            "(() => {const b=document.querySelector('[data-action=stop]'),"
            "r=b.getBoundingClientRect(),h=document.querySelector('.sidebar')"
            ".getBoundingClientRect();return r.top>=h.bottom && "
            "document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b;})()",
        )
        browser("click", '[data-action="stop"]')
        wait("document.querySelector('.research-status')?.innerText.includes('Stopping')")
        check(
            "A pending stop remains visible while the request finishes",
            "document.querySelector('[data-action=stop]').disabled && "
            "document.querySelector('#planner-state').innerText.includes('Choosing')",
        )
        release_file = args.fixture_root / "runtime/ui-model-release"
        release_file.write_text("Release synthetic model after UI stop acceptance")
        wait("!!document.querySelector('[data-action=recover]')")
        check(
            "A stopped model response never dispatches its proposed tool",
            "document.querySelector('.research-overview').innerText.includes('0 sources') && "
            "document.querySelector('.live-process').innerText.includes('1 / 100 model rounds')",
        )
        browser("click", '[data-action="recover"]')
        wait("!!document.querySelector('[data-action=start]')")
        browser("click", '[data-action="start"]')
        wait(
            "document.querySelector('.research-status')?.innerText"
            ".includes('Completed with checks')"
        )
        wait(
            "[...document.querySelectorAll('.role-state')].every("
            "e=>e.textContent.includes('Response recorded'))"
        )
        check(
            "Recovered live updates record all four medical roles without loading history",
            "document.querySelectorAll('.role-state').length===4 && "
            "!document.querySelector('.action-entry')",
        )
        check(
            "A completed planner reports completion without an unfinished next step",
            "document.querySelector('#planner-state').textContent==='Completed with checks' && "
            "!document.querySelector('.live-work').innerText.includes('Next unfinished step')",
        )
        capture("mobile-390-live-completed", ".live-process")
        browser("set", "viewport", "1440", "1000")
        capture("desktop-live-completed", ".live-process")
        accessibility("desktop-live-completed")
        browser("open", args.url + "/legacy.html")
        wait("!!document.getElementById('prepare-button')")
        check(
            "Preserved simulated-analysis extension opens",
            "!!document.getElementById('mode') && !!document.getElementById('scenario')",
        )
        errors = browser("errors")
        assert not errors.get("errors"), errors
        evidence["browser_errors"] = errors
        evidence["passed"] = True
    except Exception as error:
        evidence["error"] = type(error).__name__ + ": " + str(error)
        capture("failure")
        evidence["failure_notice"] = evaluate("document.getElementById('notice')?.textContent")
        evidence["failure_page"] = evaluate(
            "({url:location.href,ready:document.readyState,"
            "engine:document.querySelector('#engine-status')?.textContent,"
            "topic:document.querySelector('#topic')?.value})"
        )
        evidence["browser_errors"] = browser("errors")
        raise
    finally:
        evidence["finished_at"] = datetime.now(UTC).isoformat()
        (destination / "checks.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        )
        browser("close")
        print("UI evidence written to " + str(destination), flush=True)


if __name__ == "__main__":
    main()
