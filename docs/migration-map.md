# General research migration — 7 December 2026

The original journey is `index.html` → `app.js` → `/api/runs` → approval → `worker::pipeline` / `agent::run` → fixed scientific CLI tools → gates → sealed report/replay. `runs`, `events`, `agent_controls` and `agent_messages` in `store.rs` persist it. Its plan, five worker kinds, candidate registry, statistical verifier and replay all assume transcriptomics. They remain an optional legacy extension; changing their meaning would corrupt historical interpretation.

The independent metadata journey is `literature.js` → preview → `literature_searches` → `literature::worker` → `literature.py`. Its concept schema, query compiler and source registry are biomedical. `research.rs` adds shared two-search/four-open quotas and WORK membership for the original agents. `research.py` supplies identity- and license-checked PMC opening. `literature_http.py` supplies fixed endpoints, bounded transport, provenance and anonymous operation; `literature_records.py` supplies normalization and conservative deduplication. These reusable pieces have callers in CLI, controller, agent tools, exports and replay, so none can simply be deleted.

All original routes were inspected in `main.rs` and `literature.rs`: system, run create/list/detail/approve/messages/stop/bundle/report, literature plan/search list/create/detail/download/example and references. CLI dispatch includes prepare, advise, agent-turn/chat-turn, audit, discover, review/rules, replicate, literature/plan/search, research-search/open, replay and benchmark. Scientific imports, statistics, enrichment and immutable gates keep their original contracts.

Tests cover statistical references, pathological data, frozen evidence, imports/replay, provider streams, controller authority, metadata plans/adapters/deduplication, licensed opening and research quotas. Existing smoke scripts cover six scientific scenarios, real and scripted agents, retrieval, Thai/English presentation and downloads. They remain legacy regression checks; new general research needs its own acceptance record.

## Implementation decision

Add `/api/investigations` with a separate append-only revision ledger in the existing SQLite file. Each action atomically stores state, original observations, actor, arguments, result, timestamp and a hash link. Editable plans, evidence interpretations, exclusions, ideas and report revisions reference immutable searched records and saved passages. Rust owns authority, validation, budgets, cancellation, recovery and citation/export audits. Python performs fixed anonymous searches/opening and returns model decisions without execution authority.

The primary page becomes topic → editable plan → iterative searches and evidence → alternatives → selected proposal → structured sourced report. Preserve the forest/mineral design, Thai/English Simple/Advanced preferences and original text. Move the complete old entry point to `/legacy.html`, retaining its scripts, API, records and replay. Add Crossref topic search and arXiv abstract search; Europe PMC and ClinicalTrials.gov remain explicitly specialized choices. Dataset and patent adapters are unavailable, never simulated as live capabilities.

## Verification work

Exercise arbitrary domains, repeated and revised branches, actual observations and failure accounting, identifier conflicts/deduplication, quotation/locator rejection, artifact editing, reasoned exclusions, ideas/proposals, budgets, cancellation and restart/recovery. Audit exports and legacy preservation. Run Python/Rust required checks and the scientific smoke; inspect the normal new journey at desktop/mobile widths. Record actual outcomes and limitations in `docs/evidence/` and `processlog.md`.
