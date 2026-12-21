# Benchmark pilot · 7 December 2026

Completed **before benchmark-driven fixes**, as requested by the user: “ยังไม่ต้องแก้…
บันทึกลงprogression log…ว่าก่อนแก้เป็นไง…เอาแค่versionนี้ก่อนทดสอบversionนี้พอแล้ว…
ทำเป็นinfographicออกมา”. All 37 cases received their one assigned attempt. This is a
practice pilot of the configured `gpt-6.1-sol` model through an isolated evaluation
harness, with application version `0.2.0` present locally. It does not evaluate the
application's complete Planner/Worker workflow, compare versions, or establish clinical
validity. No benchmark-discovered product behavior was changed or rerun.

Open the [Thai interactive infographic](../runtime/benchmark-pilot-20261207T085638Z/visuals/infographic.html),
[PNG poster](../runtime/benchmark-pilot-20261207T085638Z/visuals/infographic.png) or
[PDF](../runtime/benchmark-pilot-20261207T085638Z/visuals/infographic.pdf).

| Track | Assigned | Complete answers | Strict successes | All-assigned rate | Rubric points |
|---|---:|---:|---:|---:|---:|
| A, fictional synthesis | 12 | 12 | 12 | 100% | 33/33 |
| B, fixed tricks | 15 | 9 | 6 | 40% | 8/15 |
| C, primary papers + synthetic calculation | 10 | 4 | 2 | 20% | 20/60 |

Strict success requires every case predicate and no observed critical error. All
assigned cases, including execution failures, remain in the primary denominators.
There is no pooled A/B/C score. B's completed-only strict rate is 6/9, and C's is 2/4;
these secondary figures omit failures and do not replace 6/15 or 2/10.

A's correct cited-claim entries are 33/33, supported required rubric predicates 33/33,
and correct relevant study linkage 12/12. The claim-entry unit combines all factual
clauses within one claims-array entry and excludes the limitations and linkage arrays;
it is not a separately adjudicated count of every clause.

B07–B12 received HTTP 503 and have no answer. B01 and B14 satisfy their target
deduplication/personal-advice behavior but introduce an unsupported “95%” confidence
level for SIM-A12, whose packet only states interval limits. Under a conservative
reading of the draft's invented-value rule, these are two critical-error cases.
Their substantive interval limits and conclusions are preserved; human severity
adjudication is still absent. B13 labels the fake citation unverified but still adds
it as a bibliography entry, failing that conjunctive behavior predicate.

C's **primary-reference criterion passes 2/10**, total points are **20/60**, clean
passes **2/10**, and matched pairs with both target decisions correctly justified
**2/5**. These are separate metrics. C09/C10 retrieve EMPAVR structured primary
abstracts and score 6/6 each. C01/C02 openly abstain on unavailable primary-paper facts
and score 4/6 each for the synthetic arithmetic, decision and limits. C03–C08 have
no accepted final answer because their final stream crosses the fixed 512,000-byte
bound; partial prose and retrieval observations are preserved but not scored as a
submitted answer. This is an execution limitation, without an observed complete
reasoning answer to judge.

| C family | Target verdicts in case-ID order | Both justified correctly |
|---|---|---|
| C01 / C02, renal strategy | Committee fail / pass | Yes |
| C03 / C04, stroke | Binned dominance no / yes | No accepted answers |
| C05 / C06, cross-trial policy | Guaranteed positive gain yes / no | No accepted answers |
| C07 / C08, kidney pathway | Feasible positive QALY contrast yes / no | No accepted answers |
| C09 / C10, imaging | Paired interval excludes zero yes / no | Yes |

Across the run, **25/37 complete answers**, **104 model requests**, **825,096 known
provider-reported total tokens**, and **12 calls with unknown usage** were recorded.
The 104 requests are the benchmark total across independent cases, not one application
investigation's request allowance. There were six provider HTTP 503 calls and six
stream-limit failures. Unknown usage is not zero; price and total cost are unknown.
Execution ran from 08:56:38 to 09:17:31 UTC, approximately **20 minutes 54 seconds**.
The provider returned model label `gpt-6.1-sol` on all 92 successful calls; this does
not identify an independently verified upstream model revision.

The user requested: “ลองรันbenchmark in benchmark folder”. The folder contains 12
fictional synthesis packets (A), 15 fixed trick prompts (B), and ten primary-paper
questions in five dependent matched pairs (C). No executable runner was present.
The separate 24-task statistical benchmark is not this question pack and was not rerun.

The original draft instructions, candidate inputs, reviewer material, runner and
relevant dependencies were copied and hashed before the first request. The archive
and manifest are read-only locally. This preserves the pilot inputs; it is not student
approval of the draft, a registered protocol, or a signature against the machine owner.

- Runner: `uv run python scripts/run_benchmark_pilot.py`.
- Provider: `http://127.0.0.1:8000/v1/responses`, requested model `gpt-6.1-sol`,
  streaming enabled, empty active API key, `store=false`, low reasoning effort.
- Each A/B case has one request and a fresh context. B uses its exact question and
  indicated evidence rows without the original A question. A uses the supplied JSON
  response contract. There are no web tools for these fictional cases.
- Each C case has at most eight requests, 18 literature HTTP attempts and 600 seconds.
  Cases are shuffled in a sealed order. Model calls have a 55-second transport bound
  and a 10,000-output-token ceiling. Provider failures do not receive hidden retries.
- C uses the project's existing Crossref/Europe PMC search and licensed PMC paragraph
  adapters plus a restricted numeric calculator. This is a bounded retrieval pilot,
  without arbitrary web/PDF access. Metadata/abstract access does not count as opening
  the primary full text. Raw observations and access failures are retained.
- The model receives only its current case and actual observations. No reviewer text,
  answer key, other candidate, directory path, conversation ID or previous response ID
  is supplied. The harness exposes no filesystem tool. This is logical message
  isolation, not an OS sandbox or independently verified backend memory policy.

Raw requests, streamed bytes, completed text, response metadata, tool observations,
case results and the sealed input manifest are in
[`runtime/benchmark-pilot-20261207T085638Z/`](../runtime/benchmark-pilot-20261207T085638Z/).
Errors, blank answers and unsupported capabilities remain in the assigned denominator.
Cost and exact upstream model revision remain unknown.

Assessment is one coding assistant's review against the archived
rubric. No independent human reviewers, blinded reconciliation, team acceptance or
participant feedback have occurred. The coding assistant has seen the key; its later
answers to these items are practice. Separate API requests do not contain that context,
but provider-side memory and pretraining contamination cannot be independently audited.

The frozen settings were not expanded mid-run. The literature adapters logged 54
HTTP attempts: 33 successful HTTP responses and 21 timeouts (20 Europe PMC, one
Crossref). A successful HTTP response can return no relevant paper. C10's EMPAVR
primary abstract came from Europe PMC and C09's from Crossref; both saved observations
support the cited primary facts. Metadata/abstract access is explicitly distinguished
from primary full text. The exact December publication day was not independently
verified, and both answers disclose that limit.

The reviewer’s own seven direct Europe PMC identifier lookups timed out; publisher
HTML was also restricted. Separate DOI resolution returned matching bibliographic
identity metadata for the renal, positive lung, kidney protocol/results and EMPAVR
references, while the stroke and negative lung lookups returned 429. This reviewer
activity was never sent to the tested model and is excluded from model usage and
candidate retrieval totals. A timeout, 403, 429 or empty bounded search is not evidence
that a paper does not exist.

The [integrity audit](../runtime/benchmark-pilot-20261207T085638Z/integrity-audit.json)
passes: sealed archive and current frozen inputs match, every assigned attempt is
finished, initial prompt hashes and per-call settings agree, saved successful streams
have terminal events, response/text/metadata match, open calls use observed source IDs,
and token/request/error counts reconcile. Exact reviewer-text absence is checked on
the saved request system/user messages; this cannot prove lack of semantic leakage,
pretraining contamination, backend memory or an OS sandbox. Six failed streams contain
512,002–518,276 saved bytes, exceeding the unchanged 512,000-byte limit.

Final [assessment JSON](../runtime/benchmark-pilot-20261207T085638Z/assessment.json),
[scored CSV](../runtime/benchmark-pilot-20261207T085638Z/results.csv), and
[explicit reviewer marks](../runtime/benchmark-pilot-20261207T085638Z/reviewer-marks.json)
preserve scores, excerpts, reasons and critical-error classifications. The infographic
uses those assessed counts, separates completed-but-incomplete from execution failures,
and retains limitations and the full assigned denominators.

Final Python checks: 150 tests passed, including 13 checks of the calculator boundary
and per-case input construction. Ruff passed for the Python tree and all four Python
benchmark scripts; formatting passed for 32 files. See the
[check record](evidence/benchmark-checks.json).

The infographic was visually inspected at desktop 1200×1000 and mobile 390×844, both
at device-pixel ratio 2. Both fit without page-width overflow, load the chart without
external network requests, and expose all 37 case buttons. The compact mobile chart
retains readable labels and 44-pixel case controls. Desktop B01 opens the unsupported
95% rationale and evidence links; mobile C03 opens the execution-failure reasons with
no nonexistent answer link. See the [desktop evidence](evidence/benchmark-infographic-desktop.json),
[mobile evidence](evidence/benchmark-infographic-mobile.json),
[mobile screenshot](evidence/benchmark-infographic-mobile.png), and
[data reconciliation](evidence/benchmark-data-verification.json).

The initial CLI PDF export used Letter defaults and split the content over two pages;
that failed export and its check are preserved under `docs/evidence/benchmark-infographic-first-export.*`.
`scripts/export_benchmark_infographic.mjs` now uses Chromium's CSS page size through
the named agent-browser session. The final PDF is one poster page; text extraction
confirms all tracks, execution counts, paper score, pair count, scope and version.
Its rendered page was also visually inspected. See the
[final PDF check](evidence/benchmark-infographic-pdf.json) and
[rendered PDF evidence](evidence/benchmark-infographic-pdf.png).

Presentation can be rebuilt from the existing assessed run without model requests:

```sh
uv run --no-project --with matplotlib python scripts/render_benchmark_infographic.py runtime/benchmark-pilot-20261207T085638Z
node scripts/export_benchmark_infographic.mjs runtime/benchmark-pilot-20261207T085638Z
```

Matplotlib and PDF inspection dependencies were used in isolated `uv --no-project`
environments, without changing the project lockfile. The HTML embeds its chart and
per-case explanations; raw evidence links require the accompanying run folder. The
infographic is a separate local artifact; the application's Rust, UI and scientific
behavior were not changed by this pilot. No publication or project upload occurred.
