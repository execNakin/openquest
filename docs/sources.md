# Sources, dependencies and retrieval coverage

## Project inputs

`GENESIS_MED_Research_Proposal_TH.pdf` supplied the project idea and intended scientific study. `YAI-Process-Log-Template.docx` and user-supplied competition text supplied the process-log structure. These originals remain at the project root. AI implementation choices, test evidence and unresolved team information are distinguished in `processlog.md`.

## Method references and proposed cohorts

| Source | Use and verification status |
|---|---|
| Ritchie et al., limma, DOI `10.1093/nar/gkv007` | Bibliographic metadata retrieved from Europe PMC earlier in development and independently checked via Crossref on 2026-12-06 (`docs/evidence/crossref-live.json`). Intended future statistical adapter; current engine is OLS. |
| Benjamini–Hochberg, DOI `10.1111/j.2517-6161.1995.tb02031.x` | Proposal-supplied reference for multiple-testing control. The paper itself was not independently retrieved in this session. Implementation uses reference tests and independent Rust recomputation. |
| GSEA, DOI `10.1073/pnas.0507477102` | Proposal-supplied method reference. Current exploratory gene-label implementation is not the complete GSEA software. |
| GEO GSE67472 and GSE4302 | Proposed discovery/replication cohorts. Not downloaded, admitted or analyzed. No biological result is claimed from them. |

`config/gene_sets.json` contains synthetic teaching sets, not curated biological pathways. No external clinical interpretation is justified by those sets.

## Literature providers

| Provider | Implemented use | Access and coverage limits |
|---|---|---|
| [Europe PMC REST](https://europepmc.org/RestfulWebService) | Focused/broad metadata and abstracts; agent opening also retrieves eligible licensed paragraph text. | Standalone search has one or two bounded pages; agents have one. Earlier metadata and licensed opening succeeded; later search timeouts remain recorded. Availability depends on source/network. |
| [NCBI E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25501/) | Optional standalone PubMed ESearch/EFetch, publication types and identifiers. | Requires real `NCBI_CONTACT_EMAIL`; optional key. Excluded from anonymous agent research. Live PubMed verification remains pending contact configuration. |
| [ClinicalTrials.gov API v2](https://clinicaltrials.gov/data-api/api) | Trial registration, status, outcomes, results-availability flag and publication links. | Live asthma retrieval succeeded. A registration and an outcomes plan are not trial efficacy results. Publication filters do not silently become registry exclusions. |
| [Crossref REST](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | General topic search; the legacy metadata workflow also verifies up to three shortlisted DOIs and update notices. | Anonymous topic search returns one page of up to eight records, with abstracts when deposited. Legacy known-DOI checks succeeded. Metadata verification does not verify study conclusions. |
| [arXiv API](https://info.arxiv.org/help/api/) | General preprint metadata and abstracts using literal keyword terms. | One page of up to eight records. Preprints are not implicitly peer reviewed; no PDF download or full-text inference. |

All external text is untrusted. The standalone search retrieves metadata/abstracts. The agent opener additionally releases paragraph text only after matching article PMCID and machine-readable CC BY, CC BY-SA or CC0 rights; raw full-text XML is not cached. Unknown rights remain unknown, with the actual abstract/metadata and access limitation retained. Retraction screening is limited to returned publication types. Crossref update notices are retained for inspection; they are not automatically treated as a retraction of the referenced work. Missing flags do not establish integrity. Broad/focused branches are recorded, conservatively deduplicated and linked to studies only with supported identifiers.

New medical/general investigations allow 24 search attempts by default, each with a three-call/30-second transport limit and one page. Existing jobs retain their saved limits. Queries are plain keyword phrases; Boolean, field and date query syntax is unsupported. The legacy standalone search has 18-call/50-second limits and at most two pages per branch. Status, original dates, provenance and caps survive export. A partial search is not a complete systematic review or proof that no evidence exists. See the dated `literature-live.json`, `literature-smoke.json`, [final legacy HTTP smoke](evidence/literature-smoke-final.json), `crossref-live.json` and investigation records for actual coverage; successful providers and failed providers must not be merged into an unsupported “all sources worked” claim.

Agent research sends no login, credential or contact email, even when optional standalone contact variables exist. New medical/general investigations default to 24 new-document attempts. The legacy planner/worker and question paths retain two search attempts and four new documents per investigation/question; searches use eight-call/40-second budgets. Attempts consume slots on failure. Opening uses three-call/25-second budgets and text is capped at 600 passages/180,000 characters with saved-text pagination. Source links, access labels, original passages/locators, payload hashes and license survive export. Legacy question artifacts have separate hashes outside the scientific seal. The [scripted retrieval acceptance](evidence/research-scripted-20261207T040809878418Z.json) uses fixtures, not genuine AI. The [later genuine legacy attempt](evidence/research-live-20261207T042913874326Z.json) selected both permitted searches but could not open a paper after Europe PMC timed out; its honest failure answer is not complete research acceptance.

### Saved example

`config/literature_example.json` is curated from three actual ClinicalTrials.gov records and the independent Crossref limma DOI lookup. It is labeled saved/curated, with original timestamps/hashes. Abstracts were stripped for the portable example. The limma record is not an asthma query result, and provider counts describe original calls rather than the four displayed rows. Opening it makes no API or model call.

### Explicitly omitted integrations

Automatic MeSH/RxNorm expansion; OpenAlex; Semantic Scholar; Unpaywall and general publisher/PDF downloading; Retraction Watch; external citation-graph/verification services; regulatory databases; repository/code search; automated risk-of-bias assessment and systematic evidence synthesis are not installed. The bounded Europe PMC opener is the only full-text path. Reserved environment variable names do not mean an adapter is implemented. No optional source is silently represented as searched.

## Software attribution

| Component | Source |
|---|---|
| Rust API/runtime | [Rust](https://www.rust-lang.org/), [Axum](https://github.com/tokio-rs/axum), [Tokio](https://tokio.rs/), tower-http, tracing. |
| Persistence and integrity | SQLite via rusqlite, serde/serde_json, sha2, uuid, zip. |
| Scientific computation | [NumPy](https://numpy.org/), [SciPy](https://scipy.org/). |
| Public API transport/parsing | [HTTPX](https://www.python-httpx.org/), defusedxml; Python standard library for provider transport. |
| Development/testing | uv, pytest, Ruff, Cargo/rustfmt/Clippy, agent-browser/Chromium for actual UI checks. |

Exact resolved dependency versions are in `Cargo.lock` and `uv.lock`. No third-party photos, remote fonts, UI component framework or paid-generated art are included. The small SVG marks/charts and UI were authored during the AI-assisted implementation. This repository does not assign a new license to the supplied proposal, competition template or third-party source text.
