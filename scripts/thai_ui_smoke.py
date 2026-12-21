#!/usr/bin/env python3
"""Verify Thai/simple comprehension, evidence identity and reversible UI preferences."""

import hashlib
import json
import os
import subprocess
import urllib.request
from datetime import UTC, datetime
from pathlib import Path


def main():
    base = "http://127.0.0.1:8787"
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = Path("docs/evidence") / ("thai-ui-" + stamp)
    destination.mkdir(parents=True, exist_ok=True)
    session = "genesis-thai-" + stamp
    checks, images = [], []

    def browser(*commands):
        process = subprocess.run(
            ["agent-browser", "--session", session, "--json", *commands],
            capture_output=True,
            text=True,
            timeout=65,
            env=os.environ | {"AGENT_BROWSER_DEFAULT_TIMEOUT": "60000"},
        )
        assert process.returncode == 0, (commands, process.stdout, process.stderr)
        response = json.loads(process.stdout)
        assert response["success"], response
        return response["data"]

    def evaluate(code):
        return browser("eval", code)["result"]

    def check(label, code):
        assert evaluate(code), label
        checks.append(label)
        print("PASS " + label, flush=True)

    def capture(name, selector=None):
        if selector:
            evaluate(
                "(() => {const target = document.querySelector(" + json.dumps(selector) + "); "
                "window.scrollTo(0, scrollY + target.getBoundingClientRect().top - "
                "(innerWidth <= 600 ? 79 : 24)); return true;})()"
            )
        browser("screenshot", str(destination / (name + ".png")))
        images.append(name + ".png")

    def fits():
        check("Page fits viewport", "document.documentElement.scrollWidth <= innerWidth")

    def detail(run):
        with urllib.request.urlopen(base + "/api/runs/" + run, timeout=15) as response:
            return json.load(response)

    browser("set", "viewport", "1440", "1000")
    browser("open", base + "/legacy.html?fresh=" + stamp + "#workbench")
    browser("wait", "#prepare-button")
    check(
        "Fresh UI defaults to Thai and Simple; advanced controls are hidden",
        "document.documentElement.lang === 'th' && "
        "document.documentElement.dataset.detail === 'simple' && "
        "!document.getElementById('seed').checkVisibility() && "
        "document.querySelector('[data-detail-mode=simple]')"
        ".getAttribute('aria-pressed') === 'true'",
    )
    check(
        "Real research and simulated analysis have separate entry points",
        "document.querySelector('.start-paths').innerText.includes('ข้อมูลจำลอง') && "
        "document.querySelector('.start-paths a[href=\"#sources\"]') !== null && "
        "document.querySelector('.source-banner').innerText.includes('ไม่ใช่ข้อค้นพบ')",
    )
    fits()
    capture("desktop-simple-start")
    draft = "คำถาม asthma ฉบับร่างที่ฉันพิมพ์ไว้"
    browser("fill", "#question", draft)
    browser("select", "#scenario", "reversal")
    browser("click", ".detail-choice [data-detail-mode=advanced]")
    browser("select", "#ui-language", "en")
    check(
        "Language and detail changes preserve user draft and scenario",
        "document.getElementById('question').value === " + json.dumps(draft) + " && "
        "document.getElementById('scenario').value === 'reversal' && "
        "document.documentElement.lang === 'en' && "
        "document.getElementById('seed').checkVisibility()",
    )
    browser("open", base + "/legacy.html?reload=" + stamp + "#workbench")
    check(
        "Language and detail preferences persist after reload",
        "document.documentElement.lang === 'en' && "
        "document.documentElement.dataset.detail === 'advanced'",
    )
    browser("select", "#ui-language", "th")
    browser("click", ".detail-choice [data-detail-mode=simple]")
    browser("select", "#scenario", "signal")
    browser("click", "#prepare-button")
    browser("wait", "#approve-consent")
    check(
        "Approval explains simulated data and still requires consent",
        "document.getElementById('approve-button').disabled && "
        "document.getElementById('approval-area').innerText.includes('ข้อมูลจำลอง')",
    )
    browser("check", "#approve-consent")
    browser("click", ".detail-choice [data-detail-mode=advanced]")
    browser("select", "#ui-language", "en")
    check(
        "Changing language preserves the approval checkbox",
        "document.getElementById('approve-consent').checked && "
        "!document.getElementById('approve-button').disabled",
    )
    browser("select", "#ui-language", "th")
    browser("click", ".detail-choice [data-detail-mode=simple]")
    capture("desktop-simple-approval", "#approval-area")
    run_id = evaluate("location.hash.slice(5)")
    browser("click", "#approve-button")
    browser("wait", "--fn", "!!document.querySelector('.plain-result')")
    check(
        "Simple result explains meaning and cannot be mistaken for real asthma findings",
        "document.querySelector('.plain-result').innerText.includes('ผลนี้หมายความว่า') && "
        "document.querySelector('.plain-result').innerText.includes('ยังไม่ใช่ข้อค้นพบ') && "
        "!document.querySelector('.plot-panel').checkVisibility() && "
        "document.querySelectorAll('.plain-result tbody tr').length === 10",
    )
    before = detail(run_id)
    assert before["run"]["result"]["llm_used"] is False
    assert before["run"]["holdout_used"] is True
    fits()
    capture("desktop-simple-result", ".result-banner")
    browser("click", ".detail-choice [data-detail-mode=advanced]")
    browser("fill", "#gene-search", "POSTN")
    browser("click", '[data-select-gene="POSTN"]')
    browser("select", "#ui-language", "en")
    check(
        "Advanced evidence remains selectable across language changes",
        "document.querySelector('.gene-name').textContent === 'POSTN' && "
        "document.getElementById('gene-search').value === 'POSTN' && "
        "document.getElementById('gene-rows').querySelectorAll('tr').length === 1 && "
        "document.querySelector('.plot-panel').checkVisibility()",
    )
    browser("select", "#ui-language", "th")
    fits()
    capture("desktop-advanced-evidence", ".result-layout")
    after = detail(run_id)
    assert before["run"] == after["run"] and before["events"] == after["events"]
    assert before["discovery"] == after["discovery"]
    assert before["replication"] == after["replication"]
    checks.append("Language/detail changes preserve numerical evidence, events and one-use holdout")
    browser("click", "#new-experiment")
    browser("wait", "--fn", "!document.getElementById('setup-area').hidden")
    check(
        "A second analysis retains a valid research form",
        "document.getElementById('experiment-form').checkValidity() && "
        "!document.getElementById('prepare-button').disabled",
    )
    evaluate(
        "window.__formActions = []; document.addEventListener('click', "
        "e => window.__formActions.push({kind:'click',id:e.target.id,"
        "tag:e.target.tagName,x:e.clientX,y:e.clientY}), {capture:true}); "
        "document.getElementById('experiment-form').addEventListener('submit', "
        "() => window.__formActions.push({kind:'submit'})); true"
    )
    evaluate("document.getElementById('prepare-button').scrollIntoView({block:'center'}); true")
    browser(
        "wait",
        "--fn",
        "(() => {const b=document.getElementById('prepare-button'), "
        "r=b.getBoundingClientRect(); return r.top>=0 && r.bottom<=innerHeight && "
        "document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b;})()",
    )
    browser("click", "#prepare-button")
    diagnostic = evaluate(
        "({actions:window.__formActions,hash:location.hash,"
        "disabled:document.getElementById('prepare-button').disabled,"
        "question:document.getElementById('question').value,"
        "notice:document.getElementById('notice').textContent,"
        "button:document.getElementById('prepare-button').getBoundingClientRect().toJSON()})"
    )
    (destination / "second-analysis.json").write_text(
        json.dumps(diagnostic, ensure_ascii=False, indent=2) + "\n"
    )
    assert any(action["kind"] == "submit" for action in diagnostic["actions"]), diagnostic
    browser(
        "wait",
        "--fn",
        "!document.getElementById('approval-area').hidden || "
        "!document.getElementById('notice').hidden",
    )
    state = evaluate(
        "({hash:location.hash,question:document.getElementById('question').value,"
        "notice:document.getElementById('notice').textContent,"
        "error:!document.getElementById('notice').hidden})"
    )
    assert not state["error"], state
    check(
        "A new analysis requires fresh consent after a previous approval",
        "!document.getElementById('approve-consent').checked && "
        "document.getElementById('approve-button').disabled && "
        "location.hash.slice(5) !== " + json.dumps(run_id),
    )

    browser("open", base + "/legacy.html#run/104c8acb-7359-48b5-94e2-d9b1922c8047")
    browser("wait", "#agent-message")
    browser("fill", "#agent-message", "คำถามที่ยังไม่ได้ส่ง")
    browser("select", "#ui-language", "en")
    browser("click", ".detail-choice [data-detail-mode=simple]")
    check(
        "Existing live conversation keeps unsent text and completed-run restrictions",
        "document.getElementById('agent-message').value === 'คำถามที่ยังไม่ได้ส่ง' && "
        "document.querySelector('#message-kind [value=steer]').disabled && "
        "document.getElementById('agent-messages').innerText.includes('AI provider')",
    )
    browser("select", "#ui-language", "th")
    browser("click", '[data-question="explainQuestion"]')
    check(
        "Plain-language question shortcut fills a draft without sending",
        "document.getElementById('agent-message').value.includes('คนทั่วไปเข้าใจ')",
    )
    browser("click", '[data-view="sources"]')
    browser("click", "#saved-literature")
    browser("wait", "#record-filter")
    check(
        "Saved research remains explicitly labeled; sources retain original text",
        "document.getElementById('literature-result').innerText.includes('ไม่ได้ค้นใหม่') && "
        "document.querySelector('.source-original-notice').innerText.includes('ภาษาต้นฉบับ')",
    )
    browser("select", "#record-filter", "article")
    browser("click", ".record-details > summary")
    original = evaluate(
        "JSON.stringify({title: document.querySelector('.literature-record h3 a').textContent, "
        "abstract: document.querySelector('.source-abstract')?.textContent ?? null})"
    )
    browser("select", "#ui-language", "en")
    check(
        "Source text and record filters survive translation without rewriting evidence",
        "JSON.stringify({title: document.querySelector('.literature-record h3 a').textContent, "
        "abstract: document.querySelector('.source-abstract')?.textContent ?? null}) === "
        + json.dumps(original)
        + " && document.getElementById('record-filter').value === 'article' && "
        "document.querySelector('.record-details').open",
    )
    browser("select", "#ui-language", "th")
    fits()
    capture("desktop-thai-source", ".literature-result-tools")
    browser("fill", "#lit-condition", "asthma")
    browser("click", "#preview-literature")
    browser("wait", "#run-literature")
    check(
        "Simple search preview preserves editable concepts and explicit approval",
        "document.getElementById('literature-preview').innerText.includes('asthma') && "
        "document.getElementById('run-literature').checkVisibility()",
    )

    for width, height in [(390, 844), (320, 780)]:
        browser("set", "viewport", str(width), str(height))
        fits()
        capture(f"mobile-{width}-thai-sources", ".literature-result-tools")
        browser("open", base + "/legacy.html#run/" + run_id)
        browser("wait", "--fn", "!!document.querySelector('.plain-result')")
        fits()
        capture(f"mobile-{width}-simple-result", ".result-banner")
        browser("click", ".detail-choice [data-detail-mode=advanced]")
        fits()
        capture(f"mobile-{width}-advanced-result", ".result-layout")
        browser("click", ".detail-choice [data-detail-mode=simple]")
        browser("click", '[data-view="method"]')
        check(
            "Glossary explains genes and held-aside data in Thai",
            "document.getElementById('view-method').innerText.includes('ไม่ได้สร้างยีนจริง') && "
            "document.querySelector('.glossary').innerText.includes('ข้อมูลอีกชุดที่กันไว้')",
        )
        fits()
        capture(f"mobile-{width}-glossary", ".glossary")
        browser("click", '[data-view="sources"]')

    browser("set", "viewport", "1440", "1000")
    evaluate("document.body.style.zoom = '2'")
    fits()
    capture("desktop-200-percent", ".literature-form-sheet")
    evaluate("document.body.style.zoom = ''")
    errors = browser("errors")
    assert not errors.get("errors"), errors
    output = {
        "at": datetime.now(UTC).isoformat(),
        "passed": True,
        "run_id": run_id,
        "llm_used_for_new_analysis": False,
        "checks": checks,
        "screenshots": images,
        "source_title_and_optional_abstract_sha256": hashlib.sha256(original.encode()).hexdigest(),
        "browser_errors": errors,
        "limitations": [
            "Chromium viewport emulation, not a physical phone or participant study",
            "Authored interface copy translated; scientific evidence remains in original language",
        ],
    }
    (destination / "checks.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    )
    print("Evidence written to " + str(destination / "checks.json"), flush=True)


if __name__ == "__main__":
    main()
