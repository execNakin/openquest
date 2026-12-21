# GENESIS MED

[Deploy OpenQuest with GitHub, Vercel and a persistent API](docs/deployment.md)

A local AI medical research assistant built with Rust and Python, continuing the supplied GENESIS MED proposal. Start with a disease or research goal, retrieve public papers, appraise evidence, compare hypotheses, challenge them through NEMESIS and develop a measurable proposal with a cited report. Rust controls actions, durable history, budgets and completion checks. General investigations remain available for other fields.

**For research and learning.** Do not enter patient records or personal genetic information. The original synthetic asthma analysis is preserved as an optional extension at **http://127.0.0.1:8787/legacy.html**, with its original gates, records and scientific meaning.

## Run locally

Install [Rust](https://rustup.rs/) with edition 2024 support and [uv](https://docs.astral.sh/uv/). Python must be 3.11–3.14. From this project root:

```sh
uv sync --extra dev
uv run python scripts/dev.py --no-sync
```

Open **http://127.0.0.1:8787**. Stop with Ctrl+C. The launcher loads supported settings from `.env`; existing environment variables take precedence. SQLite, search caches, general investigations and historical run artifacts stay in `runtime/`. No Docker, R or frontend build step is required. Anonymous literature retrieval and manual editing need no model credentials; **Start AI research** requires a running configured provider.

## Develop a research proposal

1. Enter a disease, mechanism or research goal. Medical research is the initial choice; select general research for another field. Audience, constraints and deliverables are optional. The editable starter plan is a fixed template, explicitly marked as having no model response yet.
2. Review its branches, queries, inclusion/exclusion rules, coverage questions and resource limits. Save edits before starting. Select **Start AI research**, or run each branch and write artifacts manually.
3. **Overview** links papers through shared title terms or joint citations in a saved idea or report section. Select a paper to inspect its evidence. In **AI chat**, switch between **Ask AI** for snapshot questions, **Main Agent** for directions, **Planner** for decisions and **Workers** for individual search and reading tasks. Main handles queued directions at the next decision boundary. Planner resumes automatically. Choose from 12 anonymous indexes in the investigation plan. [Search examples and live test results](docs/public-indexes.md) cover citation chains, dataset metadata, date feeds and fallback behavior.
4. Connect short exact quotes to claims, support/conflict/indirect/limitation relations, context and uncertainty. Exclude or restore sources with a reason. New interpretations never replace original observations. A later saved retraction or exclusion invalidates affected current citations.
5. Compare at least two speculative hypotheses. In medical mode, appraise every evidence entry from at least three distinct works, record a conflict or limitation, and review every alternative through NEMESIS. Explain the preferred next research step, uncertainty, risks and checks that could reverse the choice. Develop that reviewed selection into a proposal with measures, comparisons, success/failure criteria, resources and ethics. Novelty remains preliminary; experiments are proposed, not performed.
6. Edit the report's source facts, synthesis, speculative ideas, proposed experiments and limitations. Source-fact sections contain exact saved quotations. Citation links open saved evidence and locators. Download the Markdown report or evidence ZIP, then audit the extracted ZIP offline:

   ```sh
   uv run genesis-science replay --directory /path/to/extracted-bundle
   ```

New investigations default to 24 searches, 24 new documents, 100 model rounds, 100 actions, 2,000,000 reported tokens and two hours. Existing jobs retain their saved budgets. The live Planner/Worker panel automatically shows pending requests, actual decisions, tool results, role changes and consumed limits; reconnecting does not restart the work. A round is one model request, and completion or another resource limit can stop sooner than round 100. Coverage initially requires four distinct included works and two successful rounds across at least two branches. These are workflow stopping criteria, not systematic-review completeness. Review limits before changing them; models cannot expand budgets. Failed attempts count, unknown usage remains unknown, and provider cost is unknown.

Reports are developed section by section across calls, with guidance for roughly 2000–4000 words when supported by evidence. Drafts support up to 100 sections of 12,000 Unicode characters each, and proposal fields up to 8000. All saved sections retain citation checks; incomplete drafts remain drafts. More text does not establish scientific validity.

Medical completion also checks current appraisals/critique, exactly one developed selection, updated gaps and a report citing at least three distinct works. Evidence, plan or hypothesis edits require a fresh review. ARCHIVIST, HYPOTHESIS, NEMESIS and REPORTER use the same configured model; agreement is not independent scientific validation. The selected direction is the best justified next research step among the compared alternatives, without an invented probability of success or claim of a proven treatment.

**Stop research** retains work at the next action boundary; a bounded in-flight request may finish. Failure, cancellation, restart or exhausted limits requires explicit recovery, up to three times. Recovery keeps consumed attempts and starts no work automatically. Paused work can be started explicitly. The action history and ZIP retain revisions, original observations, failures and hashes.

Thai **เข้าใจง่าย** (Simple) is the default. English and **ขั้นสูง** (Advanced) preferences persist locally; switching presentation keeps editor drafts and source wording. Drafts are kept while navigating within the page; save before reloading. Citation checks establish saved-source membership and exact quotations, not semantic entailment, novelty, causality or scientific validity. Human review remains necessary.

See the [API contract](docs/api.md), [proposal continuation](docs/medical-build.md), [migration map](docs/migration-map.md) and [research methodology](docs/methodology.md).

## Feedback

Open **Send feedback** (`/#feedback`) to enter a name or nickname, a 1–5 rating and a message. Drafts and receipts persist in this browser. Delivery goes through Rust; the webhook is never exposed to the page or Python workers. Add `GENESIS_DISCORD_WEBHOOK_URL` to your private `.env` using a new Discord webhook, then restart the server. Without a webhook, drafting remains available and sending is disabled.

Optional questions ask what you used OpenQuest for, which features you tried, what work you produced, what helped and where you ran into problems. Rate relevance, explanation clarity, reference usefulness, ease of use and speed separately, or leave untried aspects unrated. All completed answers travel together in the Discord message and remain in the local draft/receipt.

Names `suri`, `su`, `ri`, `ซูริ`, `bb` and `บีบี` (trimmed, case insensitive for Latin text) reveal the optional “จีบได้มั้ย” question and send `@everyone`. Other names send ordinary feedback with mentions disabled. This name rule is not identity verification. The server makes one delivery attempt per receipt ID, preserves the outcome in SQLite and never retries an uncertain delivery automatically. Check its receipt before explicitly creating a new message.

## Optional synthetic analysis

Open `/legacy.html`. This extension retains the original workflow and all historical records.

1. Choose **ทดลองวิเคราะห์** (Try an analysis), keep the synthetic signal scenario and fixed-step mode, review the plan, check the consent box, and approve. Every new analysis needs fresh consent.
2. Read what the result means and how the selected genes behaved in the separate simulated dataset. Choose **ขั้นสูง** (Advanced) for confidence intervals, bootstrap stability, charts, gene filtering and execution records. Thai/English and detail preferences persist locally; changing them preserves the current draft and evidence without rerunning science.
3. Export the evidence ZIP and report. Extract the ZIP, then run:

   ```sh
   uv run genesis-science replay --directory /path/to/extracted-bundle
   ```

4. Try null, confounding, overlapping-cohort, label-conflict and reversed-effect scenarios. Null results and stopped runs remain in history. An approval cannot restart a completed run or reopen its holdout.
5. In **ค้นงานวิจัย** (Find research), edit public condition/intervention concepts, review the queries, then search. Inspect source coverage, publications versus registrations, original source text and provenance. Export search JSON. The saved example makes no new external request; it is an explicitly curated four-record example.

Authored interface copy is translated. Paper titles, source passages, user messages and existing model answers keep their original wording. Simple mode includes a glossary and explains simulated data, result meaning and next steps; it is not a claim of tested participant comprehension.

API approval records an action, with `identity_verified=false`; it does not authenticate a human reviewer. Automated smoke tests also approve their own test plans.

## Model configuration and legacy agent loop

The literature workspace uses repeated model requests with stage-specific role guidance over its research catalog. The optional synthetic extension's Live mode uses a planner and separate persistent worker sessions. Each chooses a tool, receives its real result or error, and continues from that observation. Its planner can revise its work plan, continue workers, request independently verified completion or stop. Rust authorizes tools, freezes the scientific protocol, locks candidates and controls the one-use holdout. Statistical values come from Python tools and independent Rust checks.

After approving a live plan, follow the planner/worker progress, ask the main agent questions while work continues, or send explicit directions to the planner. Questions use a separate read-only snapshot; directions arrive at the next planner boundary. Stop retains partial evidence and a reason. Limits are 48 investigation model calls, 18 planner turns, 10 turns per worker, five workers, 240,000 reported tokens and 15 minutes checked between actions. Questions allow up to four additional calls each. Provider cost is unknown.

Planner, workers and the question agent have `search_literature` and `open_paper`. They use Europe PMC, ClinicalTrials.gov and Crossref anonymously, without a login, key or contact email. Opening accepts only IDs returned by a search in that investigation/question. The UI distinguishes licensed article paragraphs, abstract only, bibliographic metadata, trial registration and unavailable access. Each investigation or question allows two search attempts and four new documents; failed attempts count. Question research stays outside the scientific seal and is included in exports with hashes and provenance.

Offline roles remain rules with `llm_used=false`; historical live records retain the old two-call advisory workflow. Copy `.env.example` to `.env` only if you do not already have a private `.env`.

For NVIDIA Nemotron, configure the backend and supply the key privately. This model uses streaming Chat Completions with thinking enabled, temperature 1, top_p 0.95 and a 16,384 token ceiling. Only assistant content goes into the answer.

```dotenv
GENESIS_LLM_BASE_URL=https://integrate.api.nvidia.com/v1
GENESIS_LLM_MODEL=nvidia/nemotron-3-ultra-550b-a55b
GENESIS_LLM_STREAM=true
GENESIS_LLM_API=chat_completions
```

Set `GENESIS_LLM_API_KEY` on the API server. Verify account access with a synthetic prompt before enabling live work. The local AstraSol configuration verified during development follows.

```dotenv
GENESIS_LLM_BASE_URL=http://127.0.0.1:8000/v1
GENESIS_LLM_MODEL=gpt-6.1-sol
GENESIS_LLM_STREAM=true
GENESIS_LLM_API=responses
GENESIS_LLM_API_KEY=
```

This explicitly uses `/v1/responses`. AstraSol's `/v1/chat/completions` converter lost events split across network chunks during testing. The app rejects incomplete answers; it does not infer success from valid-looking JSON or silently change providers. `chat_completions` remains the default API for other compatible providers. Restart the server after changing `.env`. [Provider contract and API guide](docs/api.md) explain both transports.

## Literature access

The literature workspace searches one bounded page of up to eight records per attempt from a named implemented adapter. Queries, dates, parameters, counts, discarded malformed records, provenance and access limits remain saved. Richer later observations stay separate under a canonical work identity and do not double-count coverage. Failed searches, successful zero results and capped coverage remain distinct.

The optional extension's standalone search page retrieves metadata from Europe PMC, optional PubMed and ClinicalTrials.gov; Crossref checks up to three article DOIs. Only that PubMed path needs a real project `NCBI_CONTACT_EMAIL`; all general and agent research excludes PubMed and sends no credentials/contact details.

The agent opener releases Europe PMC paragraph text only when the returned PMCID matches and the article provides a machine-readable CC BY, CC BY-SA or CC0 license. Otherwise it retains the actual abstract/metadata and reports the access limitation. Raw full-text XML is not cached. Reading a paper does not establish its correctness, clinical validity or complete systematic-review coverage. Medical appraisals are interpretations, not formal evidence grades.

The saved example combines three actual trial records with a separate known-DOI limma lookup. The limma paper is not an asthma search hit. Source counts refer to the original calls. See [sources and coverage](docs/sources.md).

## Verification

```sh
uv sync --extra dev
uv run pytest
uv run ruff check python scripts/investigation_smoke.py scripts/investigation_ui_smoke.py scripts/investigation_live_smoke.py
uv run ruff format --check python scripts/investigation_smoke.py scripts/investigation_ui_smoke.py scripts/investigation_live_smoke.py
uv run ruff check python scripts/agent_smoke.py scripts/agent_live_smoke.py scripts/research_smoke.py scripts/thai_ui_smoke.py scripts/ui_smoke.py
uv run ruff format --check python scripts/agent_smoke.py scripts/agent_live_smoke.py scripts/research_smoke.py scripts/thai_ui_smoke.py scripts/ui_smoke.py
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
cargo build
uv run python scripts/investigation_smoke.py --ui
uv run python scripts/agent_smoke.py
uv run python scripts/agent_smoke.py --ui
uv run python scripts/research_smoke.py --scripted
node --check web/i18n.js
node --check web/app.js
node --check web/charts.js
node --check web/literature.js
node --check web/workspace.js
node --check web/workspace-i18n.js
node --check web/feedback.js
```

With the local server running:

```sh
uv run python scripts/smoke.py
uv run python scripts/investigation_live_smoke.py --research-mode medical --topic 'Asthma airway epithelial mechanisms' --query 'asthma airway epithelium' --full-text
uv run python scripts/investigation_live_smoke.py --full-text
uv run python scripts/literature_smoke.py
uv run python scripts/agent_live_smoke.py --seed 42
uv run python scripts/research_smoke.py --run-id <completed-live-run-id>
```

`investigation_smoke.py --ui` starts an isolated server with synthetic network records and scripted model decisions. It checks medical appraisal/critique/selection, stale-review rejection, arbitrary topics, edits, citations, adapters, failures, budgets, stop/restart, exports and actual Chromium journeys. These fixtures are not genuine AI or papers. `investigation_live_smoke.py --full-text` uses the configured real provider and public APIs and requires a completed report with cited licensed paragraphs; `--research-mode medical` adds medical completion and recorded-role checks. Every attempt retains its actual evidence and failures. Replay audits history, original observations, coverage, citations and medical review currency without network/model calls or experiments.

For an existing stopped investigation, `--audit-investigation <id>` exports and checks its current state without starting work; completion assertions still apply. `--recover-investigation <id>` explicitly recovers and starts that same investigation within its existing limits, retaining consumed attempts and original observations. Each invocation writes separate dated evidence. Recovery of a failed attempt does not erase its earlier failure.

`smoke.py` checks six legacy synthetic scenarios, gates, downloads and statistical replay. `literature_smoke.py` contacts public APIs and accepts honest partial coverage. `agent_smoke.py` uses an isolated scripted provider for legacy workflow checks; `agent_live_smoke.py` checks the genuine legacy planner/workers and one-use holdout. Historical results below retain their original scope. Evidence lives in [`docs/evidence/`](docs/evidence/).

The latest [expanded feedback acceptance](docs/feedback-expanded-acceptance.md) records **58 Rust tests**, rustfmt/Clippy/build, JavaScript syntax and **44 browser/API checks**, with preserved data and enabled webhook configuration. Python/scientific behavior was unchanged; no additional benchmark or real Discord message was sent.

The [NEMESIS, search and feedback acceptance](docs/nemesis-feedback-acceptance.md) records **163 Python tests and 55 Rust tests** at that milestone, lint/format/build checks, six isolated synthetic scientific scenarios and 54 browser/API checks. A separate genuine NEMESIS diagnostic received a complete response after separating SSE overhead from the answer limit, and passed the existing Rust medical validator in memory. All seven saved investigations and original table contents matched across the authorized restart. A private webhook was subsequently configured and the server restarted ([configuration evidence](docs/evidence/feedback-webhook-config-20261211T054640Z.json)); actual Discord delivery remains unverified. These checks do not establish genuine research completion or clinical validity.

The [medical acceptance record](docs/medical-acceptance.md) and [consolidated medical evidence](docs/evidence/medical-final-acceptance.json) record the original medical milestone. The subsequent [live-progress upgrade record](docs/realtime-acceptance.md) and [consolidated upgrade evidence](docs/evidence/realtime-final-acceptance.json) cover SSE, 100-round and long-report checks: 21 API checks, 61 browser journey checks and 20 final Planner-status checks passed within their recorded scopes. That milestone's checks passed **137 Python tests and 46 Rust tests**, plus Ruff, rustfmt, Clippy and JavaScript syntax checks. Scripted decisions and source records are synthetic. **Genuine medical completion has not passed:** five Europe PMC timeouts exhausted six search attempts, leaving one successful Crossref round and no completed proposal or report. The [recovery audit](docs/evidence/medical-recovery-audit.json) verifies the paused job, retained usage (11 calls, 96,206 reported tokens, one unknown-usage call), unchanged budgets and partial export/replay. A final retrieval diagnostic still timed out. The paused job was not restarted during closeout, and the upgrade preserves original records and consumed attempts.

For browser acceptance, install `agent-browser` and Chromium, then run:

```sh
uv run python scripts/ui_smoke.py --live-run <completed-live-run-id>
uv run python scripts/thai_ui_smoke.py
```

This reads an existing successful agent-loop record, creates offline test experiments, performs a bounded public literature search, exercises both workflows at 1440 × 1000 and 390 × 844, and downloads evidence through the UI. It makes no new model call. Screenshots and the check record go to a dated directory in `docs/evidence/`; downloads go to `runtime/ui-downloads/`. The narrow viewport uses desktop Chromium, not a physical phone or Safari.

The Thai acceptance script additionally checks Thai/Simple defaults, consent, draft/filter preservation, unchanged numerical evidence/holdout use, original source text, a glossary, 320-pixel layout and 200% zoom. It uses the retained genuine run `104c8acb-7359-48b5-94e2-d9b1922c8047` for conversation display. `research_smoke.py --scripted` exercises bounded retrieval, authorization and export against explicit fixtures; its live mode requires genuine model-selected search, full-text opening and answer, plus sealed export/replay. A failed public source or model call remains a failed live acceptance attempt.

The earlier [general migration verification](docs/migration-acceptance.md) and [consolidated acceptance record](docs/evidence/investigation-migration-final-acceptance.json) record [125 Python tests and Ruff](docs/evidence/investigation-synthesis-python-checks-final.json), [38 Rust tests and build](docs/evidence/investigation-synthesis-rust-checks.json), [three-topic scripted API acceptance](docs/evidence/investigation-scripted-20261207T055628461078Z.json), [desktop/mobile artifact editing and export](docs/evidence/investigation-ui-20261207T053239611338Z/checks.json), and [all 15 inspected screenshots](docs/evidence/investigation-ui-20261207T053239611338Z/visual-review.json). Six accessibility scans reported zero violations, with partially clipped mobile-tab contrast checks left incomplete. [Historical detail, events and ZIP remain unchanged](docs/evidence/migration-preservation-synthesis.json). **Those genuine general attempts remain unsuccessful:** two exhausted their token budgets, and the third retained licensed paragraph evidence and two ideas but no accepted proposal or report after two explicit recoveries. The [audit](docs/evidence/investigation-second-recovery-audit.json) records a completed response with prose before its required JSON action and two unreadable responses; all prior observations and consumed resources remain intact.

The [final acceptance record](docs/evidence/agent-loop-final-acceptance.json) on 2026-12-07 verifies the tested source, genuine-run evidence and retained check logs. [95 Python tests, Ruff and JavaScript checks](docs/evidence/agent-loop-final-python-checks.json), [24 Rust tests, build, Clippy and rustfmt](docs/evidence/agent-loop-final-rust-checks.json), [six scientific HTTP scenarios with export/replay](docs/evidence/smoke-agent-loop-compact.json), and [scripted-provider adversarial acceptance](docs/evidence/agent-loop-scripted.json) passed. The [fixture desktop/mobile workflow](docs/evidence/agent-loop-ui-20261207T031330Z/ui-smoke.json) and [download/replay audit](docs/evidence/agent-loop-ui-20261207T031330Z/download-verification.json) also passed. Scripted-provider evidence tests application behavior; it is not genuine model inference.

The [genuine model-directed investigation](docs/evidence/agent-loop-completed-audit-104c8acb-7359-48b5-94e2-d9b1922c8047.json) completed all five workers in 418.8 seconds: 25 investigation calls, 192,079 reported tokens and one call with unknown usage. It locked ten synthetic candidates, evaluated holdout once, passed independent Rust verification, and passed report/seal/export/replay checks. A later Thai-language question answered from its frozen snapshot without changing the scientific seal. The [desktop/mobile workflow](docs/evidence/agent-loop-ui-20261207T033142Z/ui-smoke.json), [visual review](docs/evidence/agent-loop-ui-20261207T033142Z/visual-review.json) and [download audit](docs/evidence/agent-loop-ui-20261207T033142Z/download-verification.json) passed.

The [original combined live-smoke attempt](docs/evidence/agent-loop-localhost-104c8acb-7359-48b5-94e2-d9b1922c8047.json) remains failed: its concurrent question received three unreadable provider responses, although science completed. A [separate genuine run](docs/evidence/agent-loop-concurrent-localhost-160f1be1-032a-4e7e-b21c-40aad084053f.json) passed answering while science ran, delivered steering, and explicit stopping before holdout access. Its answer correctly recognized accepted approval; [snapshot hashes and read-only tools were audited](docs/evidence/agent-loop-question-snapshot-audit.json). Successful science and concurrent-conversation acceptance therefore come from separate runs. The completed investigation also recovered from one HTTP 503; these observations do not establish provider reliability.

The [genuine running-state browser check](docs/evidence/agent-loop-running-ui-cbba3bc4-eefc-4e20-bd4b-3a4a4fa58204/checks.json) verifies polling, drafts, selection, expanded worker plans and viewport fit. Three earlier genuine loop attempts stopped on provider failures without opening holdout; their [partial exports and seals passed audit](docs/evidence/agent-loop-stopped-exports.json). A fourth run reached candidate locking and [stopped at the token cap before holdout access](docs/evidence/agent-loop-token-stop-export.json). Prompts now compact repeated context, with the full trace retained. Stopped runs remain stopped; none was resumed or given another holdout permit.

Historical acceptance remains available: [original checks](docs/evidence/checks.json), [literature HTTP smoke](docs/evidence/literature-smoke-final.json), [browser workflow](docs/evidence/ui-smoke.json), [download/replay audit](docs/evidence/ui-download-verification.json), and [handoff checks](docs/evidence/handoff-checks.json). The [original live advisory run](docs/evidence/astrasol-live.json) and [39.056-second localhost recheck](docs/evidence/astrasol-local-recheck.json) used the former two-call planning/critic workflow; they do not validate the new agent loop. Browser literature searches retained original cache timestamps; PubMed remained unavailable without a contact email.

## Project map and limits

Rust/Axum owns API, SQLite, immutable hashes, permits and independent verification. Python owns scientific tools and advisory/literature adapters. `web/` contains local HTML/CSS/JavaScript. Original proposal and YAI Word template remain at the root; [`processlog.md`](processlog.md) records actual AI work, failures and unresolved team fields.

- [Architecture](docs/architecture.md), [scientific protocol](docs/methodology.md), [agent card](docs/agent-card.md)
- [API integration](docs/api.md), [public-cohort import](docs/data-import.md), [design system](DESIGN.md)
- [Sources](docs/sources.md), [remaining research](docs/roadmap.md)

The engine is SciPy OLS, not limma empirical Bayes. Exploratory enrichment is not the full GSEA software. Holdout isolation is logical, not an operating-system sandbox. The local app has no user authentication and must not be exposed as a public service. Real GEO analysis, controlled model comparisons, the proposed 288-run study, participant feedback and clinical validation remain unperformed.
