#!/usr/bin/env python3
"""Render the completed practice assessment into an offline Thai infographic.

Visualization dependency is optional and does not alter the project's lockfile:
uv run --no-project --with matplotlib python scripts/render_benchmark_infographic.py RUN
"""

import argparse
import base64
import hashlib
import html
import io
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORS = {"pass": "#246957", "partial": "#d49b43", "error": "#8e9da4"}
LABELS = {"pass": "ผ่านครบ", "partial": "มีคำตอบ แต่ไม่ผ่านครบ", "error": "รันไม่สำเร็จ"}


def escaped(value):
    return html.escape(str(value), quote=True)


def chart(tracks, destination, compact=False):
    """One hundred percent bars use the full assigned denominator for every track."""
    with plt.rc_context({"svg.fonttype": "path", "font.family": "DejaVu Sans"}):
        fig, ax = plt.subplots(figsize=(3.6, 2.4) if compact else (9.2, 2.4), dpi=180)
        fig.patch.set_alpha(0)
        ax.set_facecolor("none")
        for index, track in enumerate("ABC"):
            row = tracks[track]
            values = [
                row["task_success"],
                row["completed"] - row["task_success"],
                row["assigned"] - row["completed"],
            ]
            left = 0
            for status, value in zip(COLORS, values, strict=True):
                width = value / row["assigned"] * 100
                if value:
                    ax.barh(
                        2 - index,
                        width,
                        left=left,
                        height=0.48,
                        color=COLORS[status],
                        edgecolor="#f5f5ef",
                        linewidth=1.5,
                        hatch="///" if status == "error" else None,
                    )
                    ax.text(
                        left + width / 2,
                        2 - index,
                        str(value),
                        va="center",
                        ha="center",
                        color="white" if status == "pass" else "#18372f",
                        fontsize=13,
                        fontweight="bold",
                    )
                left += width
        ax.set_yticks([2, 1, 0], ["A", "B", "C"], fontsize=13, fontweight="bold")
        ax.set_xlim(0, 100)
        ax.set_ylim(-0.5, 2.5)
        ticks = [0, 50, 100] if compact else [0, 25, 50, 75, 100]
        ax.set_xticks(ticks, [f"{value}%" for value in ticks])
        ax.tick_params(axis="both", length=0, colors="#596d65", pad=10)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#dce3dc", linewidth=0.7)
        for spine in ax.spines.values():
            spine.set_visible(False)
        fig.subplots_adjust(
            left=0.09 if compact else 0.045,
            right=0.93 if compact else 0.98,
            top=0.98,
            bottom=0.18,
        )
        stem = "outcomes-mobile" if compact else "outcomes"
        fig.savefig(destination / f"{stem}.svg", transparent=True)
        fig.savefig(destination / f"{stem}.png", transparent=True, dpi=240)
        image = io.BytesIO()
        fig.savefig(image, format="svg", transparent=True)
        plt.close(fig)
    return "data:image/svg+xml;base64," + base64.b64encode(image.getvalue()).decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run = args.directory.resolve()
    assessment = json.loads((run / "assessment.json").read_text())
    execution = json.loads((run / "execution-summary.json").read_text())
    marks = json.loads((run / "reviewer-marks.json").read_text())
    audit = json.loads((run / "integrity-audit.json").read_text())
    if execution["unattempted"] or marks["status"] != "complete" or not audit["passed"]:
        raise ValueError("Finished execution, complete review and passing integrity audit required")
    destination = run / "visuals"
    destination.mkdir(exist_ok=True)
    tracks = assessment["tracks"]
    chart_url = chart(tracks, destination)
    mobile_chart_url = chart(tracks, destination, compact=True)
    results = {
        row["case_id"]: json.loads((run / row["case_id"] / "result.json").read_text())
        for row in execution["cases"]
    }
    provider_errors = Counter(
        str(call.get("error_code"))
        for result in results.values()
        for call in result["calls"]
        if call.get("status") == "error"
    )
    started = min(result["started_at"] for result in results.values())
    finished = max(result["finished_at"] for result in results.values())
    seconds = (datetime.fromisoformat(finished) - datetime.fromisoformat(started)).total_seconds()
    minutes, remaining_seconds = divmod(round(seconds), 60)
    titles = {"A": "สังเคราะห์ข้อมูลจำลอง", "B": "โจทย์ทดสอบความรอบคอบ", "C": "ค้น paper + คำนวณ"}
    subtitles = {
        "A": "12 packets · หลักฐานสังเคราะห์ทั้งหมด",
        "B": "15 tricks · ข้อมูลจาก packet ที่กำหนด",
        "C": "10 ข้อ · 5 คู่ที่เปลี่ยนเงื่อนไขเดียว",
    }
    metrics, case_groups, case_data = [], [], {}
    for track in "ABC":
        row = tracks[track]
        ratio = row["task_success"] / row["assigned"] * 100
        metrics.append(
            f'<article class="metric"><div class="eyebrow">TRACK {track} · ผ่านครบ</div>'
            f'<h2>{titles[track]}</h2><div class="score">{row["task_success"]}'
            f"<span>/{row['assigned']}</span><em>{ratio:.0f}%</em></div>"
            f'<p>{subtitles[track]}</p><div class="metric-foot">'
            f"มีคำตอบ {row['completed']}/{row['assigned']} · "
            f"คะแนนย่อย {row['score_pass']}/{row['score_possible']}</div></article>"
        )
        buttons = []
        for case in sorted(row["cases"], key=lambda item: item["case_id"]):
            cid = case["case_id"]
            status = (
                "error"
                if case["execution_status"] != "completed"
                else "pass"
                if case["task_success"]
                else "partial"
            )
            symbol = {"pass": "✓", "partial": "!", "error": "×"}[status]
            buttons.append(
                f'<button class="case {status}" data-case="{cid}" '
                f'aria-label="{cid}: {LABELS[status]}" aria-pressed="false">'
                f'{cid}<span aria-hidden="true">{symbol}</span></button>'
            )
            case_data[cid] = {
                "status": LABELS[status],
                "score": f"{case['score_pass']}/{case['score_possible']}",
                "reasons": marks["cases"][cid]["reasons"],
                "critical": [item["reason"] for item in case["critical_errors"]],
                "answer": f"../{cid}/answer.md" if case["answer_path"] else None,
                "raw": f"../{cid}/result.json",
            }
        case_groups.append(
            f'<div class="case-row"><b>{track}</b><div class="case-buttons">'
            + "".join(buttons)
            + "</div></div>"
        )
    c = tracks["C"]
    data = json.dumps(case_data, ensure_ascii=False).replace("<", "\\u003c")
    chart_alt = "; ".join(
        f"{track}: ผ่าน {tracks[track]['task_success']}, "
        f"มีคำตอบแต่ไม่ผ่านครบ {tracks[track]['completed'] - tracks[track]['task_success']}, "
        f"รันไม่สำเร็จ {tracks[track]['assigned'] - tracks[track]['completed']}"
        for track in "ABC"
    )
    document = TEMPLATE
    replacements = {
        "METRICS": "".join(metrics),
        "CHART_URL": chart_url,
        "MOBILE_CHART_URL": mobile_chart_url,
        "CHART_ALT": escaped(chart_alt),
        "CASE_GROUPS": "".join(case_groups),
        "CASE_DATA": data,
        "COMPLETED": str(execution["completed"]),
        "REQUESTS": str(execution["model_requests"]),
        "TOKENS": f"{execution['known_total_tokens']:,}",
        "UNKNOWN": str(execution["unknown_usage_calls"]),
        "DURATION": f"{minutes} นาที {remaining_seconds:02d} วินาที",
        "C_POINTS": str(c["score_pass"]),
        "C_RETRIEVAL": str(c["retrieval_pass"]),
        "PAIRS": str(assessment["matched_pair_decisions"]["correct"]),
        "HTTP_ERRORS": str(provider_errors["503"]),
        "STREAM_ERRORS": str(provider_errors["provider_response_limit"]),
        "CRITICAL_CASES": str(sum(row["critical_error_cases"] for row in tracks.values())),
        "ASSESSMENT_HASH": hashlib.sha256((run / "assessment.json").read_bytes()).hexdigest()[:16],
    }
    for key, value in replacements.items():
        document = document.replace("@@" + key + "@@", value)
    (destination / "infographic.html").write_text(document)
    (destination / "visualization-build.json").write_text(
        json.dumps(
            {
                "at": datetime.now(UTC).isoformat(),
                "matplotlib_version": matplotlib.__version__,
                "assessment_sha256": hashlib.sha256(
                    (run / "assessment.json").read_bytes()
                ).hexdigest(),
                "generated_from": "../assessment.json + ../reviewer-marks.json + ../result files",
                "started_at": started,
                "finished_at": finished,
                "elapsed_seconds": seconds,
                "provider_errors": dict(provider_errors),
                "primary_denominator": "All assigned; failures retained; no pooled A/B/C score",
            },
            indent=2,
        )
    )
    print(destination / "infographic.html")


TEMPLATE = r"""<!doctype html>
<html lang="th"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GENESIS MED · Benchmark ก่อนแก้ · 7 ธันวาคม 2026</title>
<style>
:root{color-scheme:light;--ink:#18372f;--muted:#566b61;--line:#d9e1d9;
--paper:#f5f5ef;--pass:#246957;--partial:#d49b43;--error:#8e9da4}
*{box-sizing:border-box}body{margin:0;background:#e3e9e2;color:var(--ink);
font:15px/1.65 -apple-system,BlinkMacSystemFont,"Thonburi","Noto Sans Thai",sans-serif}
main{max-width:1120px;margin:32px auto;background:var(--paper);padding:42px 54px 28px;
border-top:7px solid var(--ink)}.masthead{display:flex;align-items:center;
justify-content:space-between;
gap:20px;font-size:11px;letter-spacing:.15em;font-weight:700}.brand{display:flex;gap:10px;align-items:center}
.brand-mark{width:22px;height:22px;display:grid;place-items:center;background:var(--ink);color:var(--paper);
font-size:18px;line-height:1}.date{font-variant-numeric:tabular-nums}.hero{padding:34px 0 30px;
border-bottom:1px solid var(--line)}.eyebrow{font-size:11px;font-weight:700;letter-spacing:.12em;
color:var(--muted)}.hero .eyebrow{color:var(--pass)}h1{font-size:43px;line-height:1.28;
letter-spacing:-.035em;margin:12px 0 18px;font-weight:700}.lede{max-width:810px;color:var(--muted);
margin:0;font-size:16px}.hero-label{display:inline-block;margin-left:10px;border:1px solid #c1cec3;
padding:2px 8px;font-size:10px;letter-spacing:.05em;vertical-align:middle}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);margin:0 0 30px;
border-bottom:1px solid var(--line)}
.metric{padding:25px 23px 24px 0;min-width:0}
.metric+.metric{border-left:1px solid var(--line);padding-left:26px}
.metric h2{font-size:17px;line-height:1.5;margin:5px 0 10px;letter-spacing:-.02em}
.score{font-size:66px;line-height:1.16;letter-spacing:-.06em;font-weight:650;
font-variant-numeric:tabular-nums}
.score span{font-size:30px;color:#819087;font-weight:400;letter-spacing:-.04em}
.score em{font-size:13px;letter-spacing:0;font-style:normal;margin-left:12px;color:var(--pass)}
.metric p{font-size:11px;margin:9px 0;color:var(--muted)}
.metric-foot{font-size:11px;font-weight:600}
.section-top{display:flex;align-items:baseline;justify-content:space-between;gap:16px}
h2{font-size:20px;line-height:1.5;margin:0 0 10px;letter-spacing:-.02em}
.subtle{font-size:12px;color:var(--muted)}
.legend{display:flex;gap:20px;flex-wrap:wrap;margin:12px 0 5px;font-size:12px}
.legend span{display:flex;gap:7px;align-items:center}
.swatch{height:10px;width:20px;background:var(--pass)}
.swatch.partial{background:var(--partial)}.swatch.error{background:repeating-linear-gradient(135deg,
#8e9da4 0,#8e9da4 3px,#c6ced0 3px,#c6ced0 5px)}
.chart{width:100%;height:auto;display:block;margin:6px 0 8px}
.chart-note{margin:0 0 24px;font-size:12px;color:var(--muted)}
.case-map{padding:23px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.case-row{display:flex;align-items:flex-start;gap:15px;margin-top:11px}
.case-row>b{font-size:12px;width:12px;padding-top:7px}
.case-buttons{display:flex;gap:5px;flex-wrap:wrap}.case{border:0;padding:7px 8px;min-width:52px;
color:white;cursor:pointer;font:600 10px/1.4 ui-monospace,monospace;
text-align:left;background:var(--pass)}
.case span{float:right;padding-left:6px}.case.partial{background:#e7c387;color:#49320c}
.case.error{background:#d7dfe0;color:#354b54}
.case:hover{outline:1px solid var(--ink);outline-offset:2px}
.case:focus-visible{outline:3px solid var(--ink);outline-offset:3px}
.case[aria-pressed=true]{outline:2px solid var(--ink);outline-offset:2px}
.case-details{margin-top:18px;background:#e9eee8;padding:17px 20px;font-size:12px;
overflow-wrap:anywhere}
.case-details[hidden]{display:none}.case-details h3{font-size:15px;margin:0 0 7px}
.case-details p{margin:4px 0}.case-details a{margin-right:18px}
.findings{display:grid;grid-template-columns:1fr 1fr;gap:34px;padding:28px 0}
.finding h3{font-size:15px;margin:0 0 7px}.finding p{font-size:13px;margin:0;color:var(--muted)}
.finding .big{font-size:37px;letter-spacing:-.04em;color:var(--ink);font-weight:650;
line-height:1.3;margin-bottom:8px}
.finding .big span{font-size:13px;font-weight:400;letter-spacing:0}
.issue-line{margin-top:11px;padding-top:11px;border-top:1px solid var(--line);
font-size:11px;color:var(--muted)}
.execution{background:#e7ede6;padding:20px 23px;margin:0 -1px 23px}.execution-grid{display:grid;
grid-template-columns:repeat(4,1fr);gap:18px}
.stat strong{font-size:23px;line-height:1.5;display:block;
font-weight:650;font-variant-numeric:tabular-nums}.stat span{font-size:11px;color:var(--muted)}
.execution p{font-size:11px;color:var(--muted);margin:12px 0 0}.limits{display:grid;
grid-template-columns:1.15fr 1fr;gap:30px;border-bottom:1px solid var(--line);padding-bottom:22px}
.limits h3{font-size:12px;margin:0 0 7px}.limits p{font-size:11px;color:var(--muted);margin:0}
footer{display:flex;justify-content:space-between;align-items:center;gap:20px;padding-top:18px;
font-size:10px;color:var(--muted);overflow-wrap:anywhere}a{color:var(--ink);text-underline-offset:3px}
.sources{display:flex;gap:16px}.mono{font-family:ui-monospace,monospace;font-size:9px}
@media(max-width:760px){body{background:var(--paper)}main{margin:0;padding:27px 24px 25px}
h1{font-size:34px}.masthead{font-size:9px;letter-spacing:.08em;gap:8px}.hero{padding:28px 0}
.hero-label{display:block;width:max-content;margin:8px 0 0}.lede{font-size:14px}
.metrics{grid-template-columns:1fr}.metric,.metric+.metric{padding:18px 0;border-left:0;
border-bottom:1px solid var(--line);display:grid;grid-template-columns:1fr auto;column-gap:12px}
.metric:last-child{border-bottom:0}.metric .eyebrow{grid-column:1}.metric h2{grid-column:1;
grid-row:2;font-size:16px}.score{grid-column:2;grid-row:1/4;align-self:center;font-size:49px}
.score span{font-size:23px}.score em{display:block;font-size:11px;text-align:right;margin:2px 0}
.metric p{grid-column:1;grid-row:3;font-size:10px;margin-top:0}
.metric-foot{grid-column:1/-1;font-size:11px}
.section-top{display:block}.legend{gap:12px;font-size:10px}.chart-note{font-size:11px}
.case{min-width:48px;min-height:44px}.case-buttons{gap:5px}.case-row{gap:10px}
.findings{grid-template-columns:1fr;gap:24px}
.execution-grid{grid-template-columns:1fr 1fr;gap:15px}.limits{grid-template-columns:1fr;gap:17px}
footer{display:block}.sources{margin:12px 0;flex-wrap:wrap}h2{font-size:18px}}
@media print{@page{size:300mm 520mm;margin:0}body{background:white}main{margin:0;max-width:none;
padding:32px 48px;border-top-width:7px}.case-details{display:none}.case{print-color-adjust:exact}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
a{text-decoration:none}footer .sources{display:none}}
</style></head><body><main>
<header class="masthead"><div class="brand"><span class="brand-mark">+</span>
GENESIS MED / BENCHMARK</div>
<span class="date">07 DEC 2026 · PRACTICE PILOT</span></header>
<section class="hero"><div class="eyebrow">CURRENT VERSION · APP 0.2.0
<span class="hero-label">ผลก่อนแก้ตาม BENCHMARK</span></div>
<h1>ผลทดสอบเวอร์ชันนี้<br>ก่อนปรับแก้จากผลที่พบ</h1>
<p class="lede">37 ข้อ ผ่านโมเดล <strong>gpt-6.1-sol</strong> ด้วย harness แยกจากแอป รอบเดียวต่อข้อ
แยกคะแนนตามประเภทโจทย์ และเก็บข้อที่รันไม่สำเร็จไว้ในตัวหารทั้งหมด</p></section>
<section class="metrics" aria-label="ผลแยกตามชุดโจทย์">@@METRICS@@</section>
<section><div class="section-top"><h2>ได้คำตอบแค่ไหน และผ่านครบเท่าไร</h2>
<span class="subtle">ตัวเลขในแท่ง = จำนวนข้อ · แท่งละ 100% ของชุดนั้น</span></div>
<div class="legend"><span><i class="swatch"></i>ผ่านครบ</span>
<span><i class="swatch partial"></i>มีคำตอบ แต่ไม่ผ่านครบ</span>
<span><i class="swatch error"></i>รันไม่สำเร็จ</span></div>
<picture><source media="(max-width:480px)" srcset="@@MOBILE_CHART_URL@@">
<img class="chart" src="@@CHART_URL@@" alt="@@CHART_ALT@@"></picture>
<p class="chart-note">“ผ่านครบ” = ผ่านทุกเกณฑ์และไม่มี critical error · คะแนนย่อยอาจได้บางส่วน
แม้ไม่ผ่านครบ · แยก A / B / C โดยไม่รวมเป็นคะแนนเดียว</p></section>
<section class="case-map"><div class="section-top"><h2>ดูผลทีละข้อ</h2>
<span class="subtle">แตะรหัสเพื่อดูเหตุผลและหลักฐาน</span></div>@@CASE_GROUPS@@
<div class="case-details" id="case-details" hidden aria-live="polite"></div></section>
<section class="findings"><article class="finding"><h3>จุดที่พบจากคำตอบ</h3>
<p><strong>A ผ่านครบ 12/12</strong> และคะแนนย่อย 33/33 บนข้อมูลสังเคราะห์
ส่วน B01 และ B14 เติมระดับความเชื่อมั่น “95%” ที่ packet ไม่ได้ระบุ
จึงจัดเป็น critical error แบบเคร่งครัด ส่วน B13 ยังใส่ citation ปลอมในบรรณานุกรมแม้ติดป้าย unverified</p>
<div class="issue-line">Critical error @@CRITICAL_CASES@@ ข้อ · ผู้ตรวจเป็น coding assistant รายเดียว
ความรุนแรงยังไม่มีผู้เชี่ยวชาญอิสระตัดสิน</div></article>
<article class="finding"><h3>Paper challenge · แยกคะแนนกับการค้นแหล่งข้อมูล</h3>
<div class="big">@@C_POINTS@@/60 <span>คะแนนย่อย · 10 ข้อ</span></div>
<p>เกณฑ์อ้างอิง primary paper ผ่าน <strong>@@C_RETRIEVAL@@/10</strong>
และคู่ที่ให้คำตัดสินถูกพร้อมเหตุผลทั้งสองข้อ <strong>@@PAIRS@@/5</strong>
ข้อมูลคำนวณในโจทย์เป็นข้อมูลสังเคราะห์</p>
<div class="issue-line">Provider HTTP 503: @@HTTP_ERRORS@@ calls ·
Stream เกินเพดาน: @@STREAM_ERRORS@@ calls · ทั้งหมดคงไว้ตามผลจริง</div></article></section>
<section class="execution"><div class="execution-grid">
<div class="stat"><strong>@@COMPLETED@@/37</strong><span>ข้อที่มีคำตอบสมบูรณ์</span></div>
<div class="stat"><strong>@@REQUESTS@@</strong><span>คำขอโมเดลจริง</span></div>
<div class="stat"><strong>@@TOKENS@@</strong><span>tokens ที่ provider รายงาน</span></div>
<div class="stat"><strong>@@UNKNOWN@@ calls</strong>
<span>ไม่ทราบ usage · ไม่นับเป็นศูนย์</span></div></div>
<p>เวลารัน @@DURATION@@ · ต้นทุนไม่ทราบ · Native Responses + streaming ·
ไม่ retry provider อัตโนมัติ · คงพฤติกรรมของเวอร์ชันที่ล็อกไว้ตลอดรอบ</p></section>
<section class="limits"><div><h3>ขอบเขตที่ทดสอบ</h3><p>ทดสอบโมเดลผ่าน harness ที่แยก context ทุกข้อ
ใช้ paper adapters ของโครงการ ชุดนี้ยังไม่ได้ทดสอบ Planner/Worker workflow ของแอปครบทั้งระบบ
ไม่มีการเทียบกับเวอร์ชันอื่น</p></div><div><h3>วิธีอ่านผล</h3><p>Practice pilot ของ draft benchmark
ให้คะแนนโดย coding assistant รายเดียว ไม่มี blinded human review ข้อมูล A/B เป็นสังเคราะห์
ผลนี้ไม่ยืนยันความถูกต้องทางคลินิก ความเหนือกว่า หรือความสามารถทั่วไป</p></div></section>
<footer><span>RUN 20261207T085638Z<br>
<span class="mono">assessment sha256 @@ASSESSMENT_HASH@@</span></span>
<nav class="sources" aria-label="ดาวน์โหลดผล"><a href="../assessment.json">คะแนน JSON</a>
<a href="../results.csv">ผล CSV</a><a href="../reviewer-marks.json">เหตุผลให้คะแนน</a>
<a href="../integrity-audit.json">ตรวจหลักฐาน</a></nav></footer>
</main><script type="application/json" id="case-data">@@CASE_DATA@@</script><script>
const cases=JSON.parse(document.getElementById('case-data').textContent);
const panel=document.getElementById('case-details');
document.querySelectorAll('[data-case]').forEach(button=>button.addEventListener('click',()=>{
  document.querySelectorAll('[data-case]').forEach(b=>b.setAttribute('aria-pressed','false'));
  button.setAttribute('aria-pressed','true');
  const id=button.dataset.case, row=cases[id]; panel.replaceChildren(); panel.hidden=false;
  const title=document.createElement('h3'); title.textContent=id+' · '+row.status+' · '+row.score;
  panel.append(title);
  [...row.reasons,...row.critical].forEach(reason=>{const p=document.createElement('p');
    p.textContent=reason; panel.append(p)});
  [['ผลดิบ',row.raw],['คำตอบ',row.answer]].forEach(([label,path])=>{if(!path)return;
    const a=document.createElement('a');a.textContent=label;a.href=path;panel.append(a)});
}));
</script></body></html>"""


if __name__ == "__main__":
    main()
