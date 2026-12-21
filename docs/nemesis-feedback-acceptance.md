# NEMESIS transport, search outages and feedback — 11 December 2026

The local server on port 8788 now uses the corrected transport and feedback backend. Existing investigations were preserved without recovery or restart. The configured model remains `gpt-6.1-sol` through the local streaming Responses API. [Evidence and screenshots](evidence/nemesis-feedback-20261211T050919Z/README.md) distinguish genuine diagnostics, synthetic checks and read-only checks of the user's server.

## NEMESIS

Both recent failed investigations stopped after three provider failures, before saving a medical review. Their evidence and ideas were retained. A separate diagnostic replayed the saved NEMESIS request from revision 121 of `05ec98c8-c4fb-4586-90a6-3a95c201b06c`; it did not dispatch an action to that investigation.

The [original diagnostic](evidence/nemesis-feedback-20261211T050919Z/nemesis-before.json) hit the 512,000-byte stream limit at 512,165 bytes after 26.983 seconds, before `response.completed`. SSE envelopes were consuming a limit intended for answer text. Transport now bounds SSE wire bytes at 8,000,000 while retaining the 512,000-byte answer/nonstreaming limit, completion and text-consistency checks, provider and time budgets. `GateError` retains its original code instead of being relabeled as an unreadable response.

The [corrected diagnostic](evidence/nemesis-feedback-20261211T050919Z/nemesis-after.json) received 870,112 wire bytes, 2,704 text deltas and `response.completed` in 43.913 seconds, yielding `review_medical`. The provider reported 18,485 tokens. The [real Rust medical validator](evidence/nemesis-feedback-20261211T050919Z/nemesis-rust-validation.json) accepted that response against the saved state in memory, with `clinical_validity=false`. The temporary diagnostic module was removed before the final Rust checks/build. No review was inserted into the live database, no medical rule was relaxed, and a complete genuine research run has not been established by this diagnostic.

## Search outages

The [live Europe PMC probe](evidence/nemesis-feedback-20261211T050919Z/europe-pmc-live-probe.json) recorded `/fields` returning 200 and valid searches for `asthma` and `retinal prosthesis` returning 503. These are dated observations, not a claim about the service's present availability. The application cannot repair the upstream service.

Saved search history now supplies `workflow_guidance.provider_health` with each implemented adapter's latest result and consecutive unavailable attempts. Model guidance recommends another relevant implemented database or an explicit access gap after repeated failures. It does not change the plan, grant more attempts, retry a stopped job or treat failure as a successful zero-result search.

The UI separately explains service errors, timeouts, HTTP 429 and network failures, retains partial records and shows zero only for an actual successful empty search. [Seventeen API/browser checks](evidence/nemesis-feedback-20261211T050919Z/search-ui-checks.json) passed using synthetic network responses and isolated SQLite; no real research or model call was made by those checks.

## Feedback

The dedicated `/#feedback` page accepts a name or nickname, a rating and a message. Trimmed names `suri`, `su`, `ri`, `ซูริ`, `bb` and `บีบี`, with Latin case ignored, reveal the optional “จีบได้มั้ย” question and send `@everyone`. Other names omit that answer and disable mentions. Rust derives this behavior independently of browser fields. The user explicitly accepted that the unauthenticated name rule can be impersonated.

The webhook stays in Rust and is removed from Python subprocess environments. An additive SQLite receipt records one attempt per UUID with `pending`, `delivered`, `failed` or `unknown` status. Request/final-state immutability and duplicate checks prevent resending the same ID. Discord 429/rejections fail explicitly; server errors, timeout and network uncertainty remain unknown. Redirects and automatic retries are disabled. Drafts and receipt linkage survive browser reload; only a confirmed server receipt displays delivered.

[Twenty-seven feedback browser checks](evidence/nemesis-feedback-20261211T050919Z/feedback-ui-checks.json) used a synthetic API; Rust tests used a local mock webhook. Known-receipt reload testing deliberately seeded the synthetic receipt after navigation because the browser mock resets on reload; this is a controlled test setup. [Ten final UI checks](evidence/nemesis-feedback-20261211T050919Z/final-ui-checks.json) also inspected the real restarted server without API interception or a submission. Sending remains disabled there because a new webhook is not configured. Actual Discord delivery remains unverified; the previously disclosed webhook is not used.

## Verification and preservation

Python 163 tests, Rust 55 tests, Ruff lint/format, rustfmt, Clippy, build and JavaScript syntax checks passed. [Retained check logs and source hashes](evidence/nemesis-feedback-20261211T050919Z/code-checks.json) identify the checked code. The [six-scenario scientific smoke](evidence/nemesis-feedback-20261211T050919Z/synthetic-smoke.json) passed signal, null, confounded, overlap, label-conflict and reversal, including gates, export and replay, on isolated synthetic data with `llm_used=false`. This is functional regression, not a new benchmark or independent validation experiment.

Feedback and search UI fit 1440, 768, 390 and 320 px. All six desktop/mobile axe scans reported zero violations, with gradient contrast left incomplete; supplementary computed-color checks passed with minimum 6.069:1. Actual screenshots were opened and inspected. These are Chromium viewport simulations, not physical-phone/Safari tests, participant feedback or a full accessibility certification.

The [restart audit](evidence/nemesis-feedback-20261211T050919Z/restart-preservation.json) verifies all seven investigation heads/revisions/hashes and all eight pre-existing table contents against the pre-restart snapshot. No active work existed before restarting. The two recent jobs remain failed at revisions 125 and 79, each with three evidence entries, two ideas and no saved medical review. All consumed usage remains intact. A SQLite backup is retained in `runtime/`. Test servers and task-owned browser sessions are closed separately in the final handoff record; the user's server stays running on port 8788.

## Test harness findings and remaining limits

The first isolated scientific smoke failed because its source snapshot lacked the `crates` and manifest links. The fixture was corrected and the complete six-scenario suite then passed. The first search runner used a required `error_code` key where successful API observations omit null fields; it was corrected to use an optional lookup. The restart checker likewise needed an optional lookup for an absent medical review. These were test harness corrections, not reasons to bypass application gates. Earlier fixture data and failure output are retained.

No live investigation was started, recovered or silently retried; there was no new benchmark, public deployment, publication or real Discord message. Genuine diagnostics establish transport and schema behavior for the saved request, not future provider reliability, completed research, scientific truth or clinical validity. Actual Discord delivery requires the new private webhook to be configured and checked.
