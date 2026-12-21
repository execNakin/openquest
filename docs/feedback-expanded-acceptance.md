# Expanded feedback — 11 December 2026

The local feedback page now asks how OpenQuest was used and how its work turned out. It retains the dark theme, Thai/English copy, required nickname, overall rating and feedback message, and the existing conditional nickname question/mentions.

The optional questions cover seven purposes, eight features, the attempted task, seven outcome descriptions, the resulting work, strengths and problems. Five separate ratings assess relevance, clarity, reference usefulness, ease and speed. Untried aspects remain unanswered; they do not become zero ratings. These are the sender's opinions, not scientific measurements or a change to investigation status.

Rust validates structured choices, unique selections, text limits and optional ratings, then saves the normalized answers in the existing immutable request JSON. Discord receives labeled fields for every completed answer. Limits keep the message within Discord's field and total embed limits. Missing/empty experience retains the exact legacy serialization so old receipts can still be checked without resending. No schema migration or scientific behavior changed.

## Evidence

See [retained checks and screenshots](evidence/feedback-expanded-20261211T055113Z/README.md).

- All **58 Rust tests**, rustfmt, Clippy and build passed. Three new tests cover expanded validation, full Discord payload limits and legacy compatibility; the mock transport test now verifies persistence and conflict detection for changed answers under an existing ID. No Discord traffic leaves those tests.
- **26 browser checks** passed on an isolated server with a synthetic feedback API: multiple choices, partial outcomes, optional ratings, Thai/English, legacy drafts, reload, length validation, one POST, pending/delivered/unknown states and new-draft reset.
- **13 real HTTP checks** passed on isolated SQLite with no webhook: expanded and legacy schema acceptance up to the configuration gate, bad choices, duplicates, nested fields, private text, length limits and same-origin protection. No receipt was reserved.
- **5 final read-only checks** passed against the restarted real server. The page contains all questions and fits widths 1440, 768, 390 and 320 px. It was not submitted.
- Four desktop/mobile axe scans reported zero violations. Gradient contrast remained incomplete; supplementary computed-color checks on the synthetic page passed. Desktop/mobile Thai and desktop English screenshots were opened and inspected. Mobile means Chromium viewport simulation, not a physical phone or Safari.

JavaScript syntax checks passed. Python/scientific code was unchanged, so the earlier 163-test Python suite and six synthetic scientific smoke scenarios were not rerun for this feedback-only change. No benchmark or live investigation was run.

## Corrections found during checking

The first browser run found that selected values did not reach the local draft when a control emitted only `change`. The draft listener now handles both `input` and `change`; the full browser run then passed. That failed attempt remains in evidence. A final real-server check initially reused the already-open pre-edit document when opening the same URL; explicitly reloading loaded the current page, after which the checks passed. A documentation patch had an unmatched README context and was reapplied with the exact current text.

## Handoff

The server was restarted after confirming zero active runs, investigations, searches, helper requests and feedback deliveries and taking a SQLite backup. All nine original table contents and all seven investigation heads/revisions/hashes matched before and after. The private `.env` remained byte-for-byte unchanged, the provider remained `gpt-6.1-sol` over Responses, and feedback configuration remained enabled. Test resources are closed in the handoff evidence; the actual server stays at `http://127.0.0.1:8788/#feedback`.

No real Discord message was sent. Mock delivery verifies the payload and receipt behavior; real webhook delivery remains unverified until an actual user submission is accepted. Existing stopped research was not recovered, and no publication or deployment occurred.
