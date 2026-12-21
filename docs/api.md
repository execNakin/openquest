# Local API and provider integration

Base URL: `http://127.0.0.1:8787`. POST requests use `Content-Type: application/json`. Application error responses contain `error`; framework schema/body rejections may be plain text. Request bodies are capped at 512 KiB, except typed investigation actions (16 MiB to accommodate long Unicode report drafts); per-field limits still apply. Cross-origin browser writes are rejected. This is a single local workspace with no authenticated user identity.

## Medical and general research investigations

The default `/` interface uses this additive API and initially selects medical research. `/legacy.html` and all older scientific/literature routes retain their contracts.

| Method and path | Contract |
|---|---|
| `GET /api/investigations` | Latest 200 summaries and implemented/unavailable adapter capabilities. |
| `POST /api/investigations` | `201`; topic, optional goal/audience/constraints/deliverables and `research_mode` (`medical` or `general`; omission remains `general`). Returns editable deterministic plan; performs no model/network call. |
| `GET /api/investigations/{id}` | Investigation/revision/hash/state, coverage, current citation audit, `medical_review_check`, canonical exclusion/retraction checks and tool schemas. |
| `POST /api/investigations/{id}/actions` | `{revision, tool, arguments}`; synchronous edits return `200`; bounded manual search/open returns `202`. |
| `POST /api/investigations/{id}/start` | `{revision}`; `202` starts model-directed research from ready/paused. |
| `POST /api/investigations/{id}/stop` | `{}`; `200` requests cancellation at the next action boundary. |
| `POST /api/investigations/{id}/recover` | `{revision}`; `200` returns failed/interrupted/cancelled/budget-exhausted work to ready, at most three times. Starts no work and refunds no attempts. |
| `GET /api/investigations/{id}/history` | Verified revision chain summaries, actor, arguments and actual observations; full original requests/responses are in the ZIP. |
| `GET /api/investigations/{id}/activity` | Returns public activity, revision and chain_verified using the SSE verification rules. Optional `?after=revision` excludes that revision and all earlier entries. A cursor ahead of the head returns `409`. |
| `GET /api/investigations/{id}/events` | SSE `progress` events with revision ID, current detail/progress and verified public activity suffix. Optional `?after=revision`; `Last-Event-ID` overrides it. Ahead cursors return `409`, malformed headers `400`. Keepalives every 10 seconds. |
| `GET /api/investigations/{id}/bundle` | Consistent stopped-state ZIP, including partial/invalid drafts and their audit issues. |
| `GET /api/investigations/{id}/report` | Markdown only when a current report passes citation checks and work is stopped. |

```json
{"topic":"How can reflective materials reduce urban heat?","goal":"Compare evidence and develop a small measurable experiment","audience":"Research learners","constraints":"Public sources; no personal data","deliverables":"Evidence map, alternative ideas, proposal and sourced report"}
```

Topic: 3–240 characters; goal/audience/deliverables: 1–1200; constraints: up to 1200. Unknown fields and private/clinical record inputs are rejected. The Rust tool catalog in detail provides exact argument schemas: `revise_plan`, `search_branch`, `open_source`, `read_source`, `record_evidence`, `exclude_source`, `save_idea`, `develop_idea`, `write_report`, `set_gaps`, `finish`, `stop`; users additionally have `edit_brief`. `read_source` reads saved Unicode text by source ID, locator and offset, without another network call. Tool names/fields outside the catalog cannot execute.

The catalog also exposes atomic `record_evidence_batch` and `save_ideas`, and medical-only `review_medical`. The review accepts `research_question`, `appraisals`, `comparisons`, `selected_idea_id`, `selection_reason`, `critical_challenges` and `next_validation`; nested schemas are returned by the API. It requires appraisal of every evidence entry from three distinct works, a conflict/limitation, all alternative comparisons and 2–8 referenced challenges. Rust attaches the basis hash; clients cannot supply it. Medical `develop_idea` must match the current review; `finish` additionally checks exactly one developed selection, updated gaps and three distinct report-cited works. Basis edits invalidate the review and report audit. Medical exports include `medical_review.json` and its narrative in Markdown. Omitted general-mode fields are skipped when serializing historical records.

Plans use 2–8 distinct branches with provider, plain keyword query and purpose; inclusion/exclusion rules, 1–8 coverage questions, 1–40 sources, 2–8 rounds and a budget. Boolean, field and date-filter query syntax is not supported; Europe PMC and arXiv terms are compiled as literals. At least two branches must have successful searches. Search providers are `crossref`, `arxiv`, `europe_pmc`, `clinical_trials`; attempts retrieve at most eight records in one page. Identical provider/query attempts are rejected: revise the branch or choose another source. Only saved WORK IDs can be opened. Fuller/conflicting source observations retain separate IDs with canonical identity for coverage and exclusions. Paragraph release follows the identity/license checks below.

New defaults: searches 24, opens 24, model calls 100, actions 100, reported tokens 2,000,000, seconds 7200. Supported bounds: searches 2–100, opens 0–100, model calls 1–100, actions 8–160, tokens 1000–5,000,000, seconds 30–7200. Historical investigations retain their saved limits. Model plan revisions must copy the budget exactly; user edits may adjust it within bounds. Consumed usage never decreases. Queued work, failures, interrupted attempts and unknown model usage remain accounted. Monetary cost is unknown. One round means one reserved model request; tool actions have a separate counter, and completion or other limits may stop earlier than round 100.

General model transport allows at most 55 seconds per request under Rust's 65-second/remaining-time worker ceiling. The shared provider helper keeps its 40-second default for the scientific extension. Neither transport releases partial output: native streaming requires a completed terminal response matching streamed text. Provider outages retain sanitized errors and never switch to offline work.

Lifecycle: ready → running → completed/paused/failed/cancelled/budget_exhausted; restart marks active work interrupted without automatic execution. Manual search/open returns to ready. Subscribe to events for pending role/tool, public decisions, actual results and usage; detail polling remains available. `activity_error` closes an unverifiable stream; reconnect from the last verified event ID. Streams stay open after work stops to include final accounting and subsequent edits. In-flight calls may finish after cancellation; the next action cannot run. Recovery retains every observation and counter; review/increase exhausted budgets before recovery. Edits require stopped work and the latest revision (`409` on conflicts); two shared job slots return `429` when occupied. Edits after completion make the current report a draft until checked again.

Evidence needs a saved source, exact quote/locator, contextual claim, relation, limitations and uncertainty. A source-fact report section must equal one cited quote; other substantive sections require evidence IDs. Reports require all five section kinds. Explicit WORK/URL/DOI/PMC references in interpretation must match that section's saved citations. Exclusions/retractions recheck current evidence, ideas and reports. These are structural checks, not semantic entailment, completeness, novelty or validity.

`write_report` saves a whole draft with 1–100 sections; `write_report_section` accepts `{title,index,section}` and appends at the next zero-based index or replaces an existing section atomically. `read_report_section` accepts `{index}` and returns the exact saved section without network access. Each section has `{kind,text,citations}` with up to 12,000 Unicode characters; each developed proposal field allows 8000. Partial drafts can be stored/exported, but Markdown download and completion still require all five kinds. Model context contains the section inventory and previews; writing spans calls instead of squeezing the report into one response. Output allowances are 16,000 tokens for Responses and 12,000 for Chat; time and resource checks still apply.

The ZIP contains `investigation.json`, `plan.json`, `queries.json`, `coverage.json`, `sources.json`, `documents.json`, `evidence_map.json`, `exclusions.json`, `ideas.json` (including proposals), `report.json`, `citation_audit.json`, `resource_use.json`, `action_history.json`, `report.md` and `checksums.json`. Full original history includes the canonical payload for each revision. Offline `genesis-science replay` automatically selects the general audit when `investigation.json` is present; legacy statistical replay remains unchanged.

## Optional scientific experiments

| Method and path | Contract |
|---|---|
| `GET /api/system` | Engine availability, configured model/API and prototype limits. Configuration is not evidence of a successful inference. |
| `GET /api/runs` | `{runs:[...]}` history, including failed/blocked runs. |
| `POST /api/runs` | Create a proposed plan; returns `201` and `{run:...}`. Does not execute it. |
| `GET /api/runs/{id}` | Run, events, redacted manifest, planning/review and terminal results. No raw expression matrices. |
| `POST /api/runs/{id}/approve` | `{plan_sha256:...}`; `202` starts a worker only if plan and lifecycle checks pass. Approval status and its event commit atomically. |
| `POST /api/runs/{id}/messages` | `{kind:"question"\|"steer",text:"..."}`; `202` queues a separate read-only answer or planner steering. Live agent plans only, after approval. |
| `POST /api/runs/{id}/stop` | `202` requests stop at the next tool boundary; a bounded in-flight call may finish. Live agent plans only. |
| `GET /api/runs/{id}/bundle` | Terminal evidence ZIP with exact artifact hashes, source snapshot, events and report. |
| `GET /api/runs/{id}/report` | Terminal Markdown report. |
| `GET /api/references` | Methods and proposed cohort registry, separate from searched literature. |

Example create body:

```json
{
  "question": "Which synthetic asthma effects replicate independently?",
  "scenario": "signal",
  "seed": 42,
  "mode": "offline"
}
```

Scenarios: `signal`, `null`, `confounded`, `overlap`, `label_conflict`, `reversal`. Modes: `offline`, `live`. Unknown input fields are rejected. Clinical requests and unsupported research scope return `422`. Approval needs the returned exact plan SHA-256; stale/tampered plans, duplicate execution and early downloads return `409`. At most two experiments execute concurrently (`429` when occupied).

Lifecycle: `awaiting_approval` → `running` → `completed`, `blocked`, `stopped` or `failed`. New plans have schema version 2 and execution `planner_workers_v1` (live) or `offline_rules_v1`. Detail includes public `agent` plans/worker status, `messages` and `stop_requested`; full model requests/responses/observations are in the terminal ZIP. Poll until terminal, and continue polling while a question is `queued`/`answering`. Completed numerical evidence is independently checked in Rust. Null discovery leaves holdout unused. Other runs lock the full candidate family before atomically consuming the holdout permit. Startup fails interrupted investigations and answers explicitly; no automatic retry of a consumed holdout occurs.

Messages contain 1–2000 characters; at most 40 are accepted per run. Two main-agent questions may run globally, with one pending question per run. Questions use an immutable per-question evidence copy and up to four calls for inspection, public research and answering, separately accounted from the investigation. Message status is `queued`, `answering`, `answered` or `failed`; response includes answer, evidence keys, snapshot time and provider usage. Steering status becomes `delivered` with `delivered_round`, or `undelivered` if the run ends first. Steering requires a running investigation without a stop request; otherwise `409`. Late steering/stop is checked atomically before completion sealing. Questions remain available after completion and cannot alter the scientific seal. Their exported transcripts are separately included as `agent_messages.json` and `agent_conversations.json`, including separately hashed research artifacts.

An approval event uses actor `APPROVAL` and `identity_verified=false`. API tests approving a plan do not establish human participation. Completed artifacts are sealed; changed artifacts cannot be released. Exports from failed runs preserve available evidence without claiming a completed scientific result.

## Literature

| Method and path | Contract |
|---|---|
| `POST /api/literature/plan` | Validate editable concepts; return `query_plan`, exact `queries`, `plan_sha256`, warnings and budgets. |
| `POST /api/literature/searches` | `{plan: query_plan, plan_sha256:...}`; `202` returns a new search ID. |
| `GET /api/literature/searches` | `{searches:[...]}` persisted history. |
| `GET /api/literature/searches/{id}` | `{job, result}`; `result` is null while running or after tool failure. |
| `GET /api/literature/searches/{id}/download` | JSON containing job, verified result and original normalized source records. |
| `GET /api/literature/example` | Clearly labeled curated saved example; no live retrieval. |

Example preview input:

```json
{
  "condition": "asthma",
  "condition_synonyms": ["bronchial asthma"],
  "intervention": "inhaled corticosteroids",
  "intervention_synonyms": [],
  "comparator": "",
  "outcome": "",
  "population": "",
  "date_from": null,
  "date_to": null,
  "language": "",
  "evidence_type": "all",
  "page_size": 5,
  "max_pages": 1,
  "verify_dois": true
}
```

Page sizes: 5, 10 or 20. Pages: 1 or 2 per branch. Evidence type: `all`, `systematic_review` or `clinical_trial`. At most five literal aliases per concept. The default query branches are focused and condition-only broad; both retain publication filters. Registry queries apply condition/intervention only, with an explicit warning about unsupported publication filters. No automatic MeSH/RxNorm terminology expansion runs; supplied terms are also searched in indexed MeSH fields.

The literature digest describes the canonical semantic plan; submit the exact normalized `query_plan` from preview. A changed plan hash returns `409`. One search/preview worker runs at a time (`429` when occupied). A search has an 18-call/50-second transport budget, a 70-second worker ceiling, bounded retries and provider pacing. Cached responses retain original retrieval time and provenance.

For independent digest verification, use SHA-256 of UTF-8 `json.dumps(query_plan, sort_keys=True, ensure_ascii=False, allow_nan=False)` with Python's default separators. The stored `plan.json` can use different JSON whitespace; compare its parsed content to the plan. Result/source inventories use exact file-byte hashes.

Job status is `searching`, `ok`, `partial`, `unavailable` or `failed`. Provider `ok` with zero records is a completed zero-result request. `unavailable` describes a provider failure, while `omitted` describes an intentionally uncalled source. Page caps are separate. Overall partial coverage may contain useful records. `llm_used=false` and `untrusted_content=true` are explicit. Repeated publications are deduplicated conservatively; linked reports remain distinct from the underlying study and trial registration.

Rust verifies saved plan/result/source consistency before releasing detail or download. A source inventory hashes `normalized_sources.json`; result SHA-256 is stored in SQLite. Altering the plan, result or normalized source file returns `409`. Raw public API responses stay in the server cache and are not added to search exports. The normalized records, query plan, provider request log, origin, timestamps, DOI checks, limitations and omissions are exported.

## Agent public research tools

These are model-selected actions dispatched by Rust, not arbitrary HTTP endpoints or model-native network access. Planner, workers and the question agent receive both tools. No login, API key or contact email is sent. Sources are Europe PMC, ClinicalTrials.gov and Crossref; optional PubMed on the standalone search page is excluded from this path.

| Action | Arguments and result |
|---|---|
| `search_literature` | Required `condition` (2–160 characters), optional `intervention` (up to 160) and `evidence_type` (`all`, `systematic_review`, `clinical_trial`). Returns searched records with exact WORK IDs, access/coverage labels, source URLs, query plan, dates and provenance. |
| `open_paper` | Required searched `record_id` matching `WORK-[a-f0-9]{20}`, optional Unicode character `offset` (0–180,000). New documents start at zero. Returns access level, original passages and locators, source link, license/status and `next_offset`; no URL/path parameter is accepted. |

Concepts are literal phrases. A search gets eight HTTP calls/40 seconds, five records per branch and one page; at most three article DOIs are checked. Each investigation shares two searches and four new-document slots across planner/workers. Each question has its own slots; its four model calls also include the final answer. Failed attempts consume slots. Opening has a three-call/25-second budget. Calls share the literature permit and bounded worker ceiling.

`access_level` is `full_text`, `abstract`, `metadata` or `registry`; unsuccessful opening retains its explicit `full_text_status` or unavailable artifact. Full text requires matching PMCID and a machine-readable CC BY, CC BY-SA or CC0 license. XML is parsed safely and not cached. At most 600 passages/180,000 characters are saved, with 6,000-character pages; the same ID and `next_offset` read saved content without another HTTP request. Registry fields do not establish trial results. An open-access flag alone does not authorize full-text release.

Investigation artifacts are named `research_search_1.json` through `research_search_2.json` and `research_paper_1.json` through `research_paper_4.json`; questions use `chat_` instead of `research_`. Detail/answers expose `research_sources` with source URL, title, ID, artifact, access level, license and full-text status. Answers also expose exact-byte `research_hashes`. Export verifies question hashes and embeds text/provenance in `agent_conversations.json` → message ID → `research_artifacts`; replay audits those hashes. New question research never rewrites the scientific seal or event log. Cited WORK IDs must belong to a referenced research artifact; this membership check does not prove the model's interpretation of a passage.

## Agent provider contract

The default NVIDIA setup needs only a server-side `NVIDIA_API_KEY`. It selects the NVIDIA endpoint and Nemotron model; no provider fallback runs. Explicit `GENESIS_LLM_*` settings override these defaults for other compatible providers:

| Setting | Meaning |
|---|---|
| `NVIDIA_API_KEY` | NVIDIA credential kept on the API server; enables the default provider and model. |
| `GENESIS_LLM_BASE_URL` | Optional override: HTTPS or loopback HTTP base ending in `/v1`, without credentials. |
| `GENESIS_LLM_MODEL` | Optional requested model identifier override. |
| `GENESIS_LLM_API_KEY` | Backward-compatible key name for other provider configurations. |
| `GENESIS_LLM_STREAM` | `true` for SSE; defaults to `true` for NVIDIA and `false` for custom providers. |
| `GENESIS_LLM_API` | `chat_completions` (default) or `responses`. |

Chat requests use `/chat/completions`, `messages`, `temperature:0` and `max_tokens:1800` for agent decisions (900 for historical advisory calls). The SSE reader requires `finish_reason:"stop"`; `[DONE]` alone is insufficient. Truncated foreign `response.*` events in the chat stream are counted, not used as advice. Explicit failure events are rejected.

Responses requests use `/responses`, `input`, and `max_output_tokens:16000` for general research decisions, 2800 for legacy agent decisions and 1600 for historical advice. General Chat Completions decisions use `max_tokens:12000`. Streaming requires a valid `response.completed` whose response status is `completed`. The final assistant output must match accumulated text deltas. Reasoning output is ignored; unexpected native tool-call output, refusals, incomplete responses, explicit error events and malformed data fail validation. Nonstreaming Responses output also requires completed status. Neither transport infers success from parsable JSON. Responses support is explicit; the separate gateway project was not modified.

Both transports cap extracted answer text and nonstreaming response bodies at 512,000 bytes. SSE has a separate 8,000,000-byte wire envelope for event overhead; exceeding either cap fails explicitly. `GateError` codes survive parsing rather than becoming an unreadable-response error. The transport default remains 40 seconds; general research explicitly uses 55 seconds and a Rust subprocess ceiling of 65 seconds, capped by remaining job time. It returns exactly `tool`, `arguments` and `summary`. Legacy agents have a 90-second ceiling and additionally return `plan` and `evidence_ids`. Python validates envelopes; Rust independently authorizes actions and arguments. Invalid output returns as feedback with recorded usage. The general context includes editable plan, saved source previews/locators, artifacts, usage, gaps and latest actual observation; the legacy context contains frozen scientific evidence and compact worker summaries. Full original requests, responses and observations remain saved. A model `finish` only requests completion; Rust rechecks the evidence. No arbitrary code/network tools or threshold/candidate overrides exist.

Investigation caps: 18 planner turns, 10 turns per worker, five worker sessions, 48 total provider calls, 240,000 reported tokens and 15 minutes at action boundaries. An in-flight response can cross the token cap; its selected action is cancelled before dispatch. Three consecutive provider failures stop without fallback, with two- and six-second delays before the next attempt. Stop/time limits are rechecked after a delay. Questions use the same bounded recovery inside their four-call cap; their retry records remain outside the scientific seal. Unknown usage is explicitly reported rather than treated as zero. Historical advisory JSON has `summary`, `evidence_ids` and `limitations`; historical runs remain readable/exportable.

Accepted turns record requested/returned model, endpoint, API, streaming flag, duration and reported token total (null if unavailable). Provider cost remains unknown. HTTP failures are sanitized; raw provider error bodies and credentials are not logged. Live errors never silently select offline actions.

The original requested AstraSol `/v1/chat/completions` stream was tested and rejected when incomplete. Native Responses retrieval subsequently completed both live roles through the application; see [live run, export and replay evidence](evidence/astrasol-live.json), with earlier transport/adapter checks in `astrasol-native.json` and `astrasol-adapter.json`. Evidence records the actual endpoint used.

## Feedback delivery

| Method and path | Contract |
|---|---|
| `GET /api/feedback/config` | Only `configured: boolean`; never returns the webhook. |
| `POST /api/feedback` | `{submission_id: UUID, name, rating, message, flirt_answer?, experience?}`; `202` records pending delivery, `200` returns an identical existing request. Different content under an existing ID returns `409`. |
| `GET /api/feedback/{id}` | `{id,status,error_code}` only; no feedback text or credentials. Invalid ID `400`, missing receipt `404`. |

Name is trimmed, 1–80 Unicode characters without controls; rating is an integer 1–5; message is trimmed, 5–3000 characters and at most 3000 UTF-16 units. Patient-record/personal-genetic inputs are rejected. Unknown fields are rejected. `flirt_answer` is optional `yes`, `no` or `maybe`. Only the server determines whether the name is one of `suri/su/ri/ซูริ/bb/บีบี`; Latin matching ignores case and outer whitespace. Those names receive the extra question in the embed and `content:"@everyone"`, with `allowed_mentions.parse:["everyone"]`. Other names discard a hidden answer and set `parse:[]`. This is user-entered nickname matching, not authenticated identity.

Optional `experience` collects usage and the user's assessment of the work. Its fields are:

| Field | Accepted values |
|---|---|
| `purposes` | Unique list of `learn`, `coursework`, `research`, `ideas`, `evidence`, `exploring`, `other`; defaults to `[]`. |
| `features` | Unique list of `search`, `ideas`, `nemesis`, `proposal`, `report`, `evidence_chat`, `export`, `simulation`; defaults to `[]`. |
| `task`, `results`, `strengths`, `issues` | Optional trimmed strings, respectively at most 300, 500, 300, 500 characters and the same maximum UTF-16 units; default empty. |
| `outcome` | Optional `not_tried`, `in_progress`, `stopped`, `partial`, `useful_after_edits`, `met_goal`, `not_useful`; defaults to null. These are user opinions, not changes to research status. |
| `ratings` | Optional object: `relevance`, `clarity`, `sources`, `ease`, `speed`, each an integer 1–5 or null. Unrated means not assessed; it is never converted to zero. |

Nested unknown fields/choices, duplicate choices, controls and patient-record/personal-genetic text are rejected before delivery. Empty surveys normalize to no experience field, keeping legacy request hashes compatible. Answers are saved in the existing immutable request JSON without a schema migration and sent as labeled Discord embed fields. Text limits keep a fully filled submission within Discord's 6000-unit embed limit and 1024-unit field limit. Drafts and receipt restoration also retain these answers. No question about a feature requires the user to have used it.

Set the private server variable `GENESIS_DISCORD_WEBHOOK_URL` to an official HTTPS `discord.com/api/webhooks/{id}/{token}` or `discordapp.com` URL, without credentials, port, query or fragment. Missing/invalid configuration disables delivery (`503`) without reserving a receipt. Two concurrent deliveries are allowed; full capacity returns `429` without reserving an ID. The server strips this variable from every Python subprocess. No endpoint, browser code, model context or logged HTTP error receives its value.

SQLite atomically reserves the ID and immutable normalized request/hash before one asynchronous POST with `wait=true`. `pending` becomes `delivered` on 2xx, `failed` on 429/other rejection (including redirects), or `unknown` on 5xx/network/timeout. The client uses 4-second connection and 10-second total limits, follows no redirect and makes no automatic retry. Startup changes interrupted pending receipts to `unknown`; it never resends them. A duplicate ID returns its saved state, including while pending. Creating a new ID is an explicit new submission and can duplicate an earlier uncertain delivery.

The browser preserves drafts/receipts locally, locks a submitted receipt, polls a pending receipt while this page is open, and offers a manual status check when delivery is unknown. An absent receipt restores the draft for explicit submission with the same ID. Only a server-confirmed `delivered` state displays successful delivery. This local workspace has no authenticated sender or anti-spam identity system.
