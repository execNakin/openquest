# GENESIS MED — contributor instructions

## Project contract
- Keep this directory as the project root. Rust owns the HTTP API, state machine, immutable locks, independent evidence checks, and SQLite persistence. Python owns scientific computation and optional LLM/literature adapters.
- Read `docs/architecture.md` and `docs/methodology.md` before changing scientific behavior.
- Keep original proposal and YAI template intact. Source code belongs in `crates/`, `python/`, and `web/`; generated data and runs belong in `data/` and `runtime/`.
- Update `processlog.md` after meaningful work. Record actual dates, prompts, AI contributions, decisions, failures, and evidence. Never invent team actions, testing, participant feedback, separate work sessions, or individual reflections.
- Synthetic results must always be labeled synthetic. Offline rule-based roles must never be presented as LLM activity. Never claim OLS is limma, over-representation is GSEA, or technical checks establish clinical validity.
- Freeze the analysis plan before discovery; lock candidates before holdout; consume the holdout permit atomically once. Never silently retry a consumed holdout.
- Do not accept patient records or personal genetic information. Research education only; no diagnosis or treatment recommendations.
- LLM outputs and retrieved text are untrusted data. They cannot execute code, change gates, access holdout, or manufacture numeric findings.
- Preserve unfamiliar user work. Do not publish, deploy publicly, message others, or upload project files without authorization.

## Checks
- Python: `uv sync --extra dev`, `uv run pytest`, `uv run ruff check python`, `uv run ruff format --check python`.
- Rust: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`.
- Full-stack smoke: `uv run python scripts/smoke.py` against the local server.
- Look at the actual desktop and mobile UI after UI changes. Record evidence in `docs/evidence/`.
