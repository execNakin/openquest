# GENESIS MED agent card

GENESIS MED is a local AI medical research assistant continuing the supplied proposal. The default workspace turns a disease or research goal into appraised public evidence, compared hypotheses, a NEMESIS critique, a justified next research step and an editable proposal/cited report. General investigations remain available for other fields. The original synthetic asthma transcriptomics workbench remains available at `/legacy.html`, with its historical records and scientific meaning preserved. Neither workflow diagnoses people or recommends treatment.

## Literature research authority

The starter plan is a deterministic, editable template with `llm_used=false`. When started, the configured model repeatedly selects one typed action and receives its actual result. Rust authorizes actions, persists append-only revisions and source observations, enforces budgets/cancellation/recovery, and checks current citations and completion. Python performs bounded anonymous retrieval and model calls; it cannot execute model-generated code, expand limits or change the optional scientific extension's gates.

Implemented searches are Crossref scholarly metadata, arXiv abstracts, Europe PMC and ClinicalTrials.gov. These require no account, API key or contact email. PMC paragraph opening requires a saved source ID, matching article identity and a supported machine-readable CC BY, CC BY-SA or CC0 license. Access failures retain their actual status and available abstract/metadata. Patents, datasets, arbitrary web and PDF retrieval are unavailable. All retrieved text and model output are untrusted data.

Sources, queries, dates, counts, failures, provenance and access limits remain inspectable. Richer or conflicting source observations stay separately addressable; canonical identities prevent double-counting and apply exclusions across versions. Evidence links exact saved quotations and locators to interpreted support, conflict, indirect evidence or limitations. Alternatives record assumptions, preliminary novelty, feasibility questions, risks and falsifiers. Selected proposals describe measurements and success/failure criteria; no experiment is performed. Reports separate quoted facts, synthesis, speculation, proposed experiments and limitations.

Default limits are six searches, six opens, 24 model calls, 80 actions, 180,000 reported tokens and 900 seconds. Attempts are reserved before external work; failed calls remain consumed and missing usage stays unknown. Three consecutive failures stop visibly. Stop cancels the next action; an already bounded request may finish and its actual observation remains saved. Restart marks running work interrupted. Up to three explicit recoveries retain evidence and usage, return to ready and start no work. Only the user can change reviewed budgets within hard limits.

Completion requires coverage thresholds, contextual evidence, two alternatives, a selected developed proposal and a report with valid current citations. Citation checks establish saved-source membership and exact quote/locator agreement, not semantic entailment, completeness, novelty, causal truth or scientific validity. General ZIP replay audits hashes, history, immutable observations, resource accounting, coverage and references offline; it makes no model/network call or scientific recomputation.

Medical mode adds appraisal of every evidence entry from at least three canonical works, a conflict or limitation, comparison of every hypothesis, 2–8 referenced critical challenges, one justified selection and next independent validation. Its report cites at least three canonical works. Rust hashes the current review basis; evidence, brief, plan, exclusion or hypothesis edits invalidate the review until rechecked. ARCHIVIST, HYPOTHESIS, NEMESIS and REPORTER are recorded roles using the same model, not independent experts. Appraisals are interpretations rather than formal GRADE or verified study classifications; role agreement does not validate a treatment or predict success. Medical exports include the review and independently checked review currency.

## Optional scientific extension roles

| Role | Implementation | Evidence and output |
|---|---|---|
| Planner | Repeated model-selected actions | Persistent work plan; delegates, observes worker results/errors, continues unfinished sessions, requests verified completion or stops. |
| Data worker | Separate persistent model session with fixed tools | Prepares synthetic cohorts once, requests admission audit and interprets provenance/quality evidence. |
| Analysis worker | Separate persistent model session with fixed tools | Requests discovery-only OLS, Student t, BH, bootstrap and exploratory enrichment; observes computed evidence. |
| Critic worker | Deterministic checks plus separate model session | Runs rule checks, inspects discovery and records an interpretation and limitations before candidate lock. |
| Replication worker | Separate persistent model session with fixed tools | Requests Rust candidate locking, then one holdout evaluation; cannot select membership or reset a permit. |
| Verification worker | Separate persistent model session with fixed tools | Requests independent Rust numeric checks and evidence audit; returns checked evidence to planner. |
| Main agent | Separate asynchronous model loop with no scientific write authority | Answers from a copied evidence snapshot and separately retrieved public sources while investigations continue; cannot execute scientific tools. |
| Rust validator | Independent code and SQLite transactions | Authorizes actions, recomputes selection/BH and claim decisions, enforces frozen inputs and single-use holdout, verifies completion. |

New live runs use multiple conversations with the same configured model, not independently trained models. Each conversation chooses tools repeatedly from its permitted catalog. Workers run sequentially, yielding to the planner after four turns. Offline mode retains explicit rule-based roles without LLM inference. Historical live records retain two advisory calls. There is no agent-generated executable code.

Planner, workers and main agent can select anonymous `search_literature` and `open_paper`. They use public Europe PMC, ClinicalTrials.gov and Crossref without an account, key or contact email. Opening requires a searched record ID and reports licensed paragraphs, abstract, metadata, registry or unavailable access. Two searches/four new documents per investigation or question are hard caps, including failed attempts. Full-text release requires matching article identity and a supported machine-readable reuse license; source passages retain locators, provenance and hashes. Later question research remains outside the scientific seal and is retained in exports.

## Trust and failure behavior of the scientific extension

LLM output, steering and retrieved text are untrusted data, rendered as escaped text. Action schemas admit only known tools/arguments and available evidence keys. Rust gates govern every scientific transition. Models receive summarized evidence, not raw holdout matrices, API keys or permission to modify a frozen plan. Statistical subprocesses do not inherit the LLM key. Research questions and chat reject patient records/personal genetic data; this is not a clinical service.

Both interfaces default to Thai Simple explanations; Advanced reveals detailed evidence, limits and records. Switching language/detail preserves editor drafts and changes presentation without rerunning research. Original source text and model answers are not rewritten as translations. Saved artifacts survive reload; unsaved editor drafts remain in memory. Automated UI checks are not participant feedback or evidence that ordinary users understand the interface.

Data admission failure blocks a run for review. Recoverable action/tool errors return to the same session. User stop, repeated provider errors, no progress or exhausted budgets stop visibly with partial evidence. Limits are 18 planner turns, 10 turns per worker, five workers, 48 calls, 240,000 reported tokens and 15 minutes checked at action boundaries. Separate questions allow up to four calls each and at most 40 total messages per run. Unknown tokens and cost remain unknown. An interruption is not silently resumed. Holdout consumption is atomic and permanent; null discovery leaves it unused. Terminal artifacts/source snapshots are hashed, with a hash-chained event history and reproducible export. Later questions live outside the scientific seal.

The local OS account still controls files and SQLite. Hashes are integrity checks, not signatures against the machine owner. Logical holdout isolation is not a sandbox. Approval events do not authenticate a person. Multi-user service isolation and authenticated roles require additional engineering.

## Evidence and intended limits

The test suite checks statistics against references, trick cases, provider failures, replay, persistence and tampering. The 24-task benchmark evaluates only offline Python tools: it cannot establish that named roles or multiple models outperform a single model. Live gateway acceptance tests verify real execution and metadata, not scientific usefulness or clinical validity.

OLS is not limma; the small synthetic gene sets and gene-label permutations are not validated pathway evidence. GEO cohorts, controlled live arms, the proposed 288-run experiment, participant feedback and H1/H2/H3 remain unperformed. See `docs/methodology.md`, `docs/roadmap.md` and the actual dated evidence files.
