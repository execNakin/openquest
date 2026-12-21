# Research methodology

## Medical literature investigations

The default UI continues the proposal's medical research intent: disease/goal → public evidence → competing hypotheses → NEMESIS critique → justified selection → measurable proposal → cited report. Other public research topics remain available through general mode. The starter plan is a deterministic editable template, not an AI inference or a registered systematic-review protocol. Researchers can specify audience, constraints, deliverables, inclusion/exclusion rules, branches, questions, coverage thresholds and limits. The model may revise its searches from observations; it cannot expand resource budgets or scientific authority.

Each investigation search covers a bounded subset of a [public index](public-indexes.md). Preserve actual terms, dates, counts, failures, normalized originals, identifiers, cache origin, provenance, exclusions and access limits. Interpret registrations, preprints, dataset metadata and citation links according to their source. A citation link carries no judgment about agreement. A registry entry alone cannot establish outcomes. Study design labels use explicit publication types. Retraction flags depend on available provider metadata. Dataset files, patents, arbitrary web pages and PDFs are outside this workflow.

The evidence map records an exact saved quote and locator, a contextual claim, support/conflict/indirect/limitation relation, limitations and uncertainty. These relations are interpretations. Exclusions/restorations are reasoned append-only records; later versions retain earlier observations. Source identity and machine-readable reuse license must pass before PMC paragraphs are released. A full-text opening can fall back honestly to the existing abstract/metadata if inaccessible. Retraction status may remain unknown; this is not a complete integrity-monitoring service.

Generate at least two speculative alternatives with evidence links, a reasoning bridge, assumptions, preliminary novelty, feasibility questions, risks and falsifiers. Develop a selected idea into a proposed hypothesis, method, measures, comparisons, success/failure criteria, resources and ethics. No experiment is performed by this workflow. Reports keep exact source-fact quotations separate from synthesis, speculation, proposed experiments and limitations. All substantive sections cite saved evidence; uncited limitations may describe missing information.

Completion checks coverage criteria (initially four distinct included sources and two successful searches across two branches), evidence, alternatives, a proposal and current citation validity. Those thresholds do not establish adequate coverage, semantic entailment, novelty, causality, efficacy or scientific validity. Appropriate human/domain review remains required. General export replay is an integrity and reference audit, not scientific recomputation or new research.

Medical mode additionally requires abstract/paragraph evidence from at least three distinct works, a conflict or explicit limitation, and appraisal of every evidence entry by study type, population/model, intervention/exposure, comparator, reported outcomes and limitations. Missing information stays unknown. Trial registrations must retain their registry classification. Study classifications are interpretations of available text, not formal GRADE assessments.

All saved hypotheses must be compared for potential research benefit, risks, feasibility, uncertainty and prioritization. NEMESIS records 2–8 evidence-linked critical challenges and the checks needed to address them. Its review explains why one next research step is preferred, which assumptions could reverse that selection and what independent validation is needed. ARCHIVIST, HYPOTHESIS, NEMESIS and REPORTER use the same configured model; agreement is not independent corroboration. Human edits are attributed separately. No calibrated success probability, proven treatment or experimental result is produced.

A medical proposal can develop only the currently reviewed choice. Changes to its evidence, question, search plan, exclusions or alternative content require a fresh review before completion and report download. Final completion requires exactly one developed selection, updated evidence gaps and a report citing evidence from at least three canonical works. The independent Python export audit checks the same review basis and reference/completion conditions without network or model calls.

## Preserved synthetic transcriptomics protocol — implementation v0.1

The following protocol applies only to `/legacy.html` and its existing `/api/runs` records. General research does not inherit its asthma, gene, cohort or holdout requirements.

## Data

Default cohorts are **synthetic** log2-scale expression matrices, with independently seeded discovery/holdout cohorts, 80 samples and 300 genes each. Gene symbols are illustrative; injected effects are not findings about those genes in real asthma. Age, binary sex, and balanced batch covariates are simulated. Null, batch-confounding, overlapping-subject, label-conflict, and direction-reversal scenarios are provided. The generator keeps its oracle separate from worker inputs.

Real-cohort import is local and explicit: log2, normalized, gene-level public expression CSV and de-identified sample metadata CSV, with a manifest recording provenance, annotation, cohort compatibility, and how independence was checked. No automatic normalization, probe mapping, smoker exclusion, or independence inference is invented. Import does not make a dataset scientifically admitted; the researcher must complete those checks. GSE67472/GSE4302 remain planned sources until audited data is supplied.

## Frozen analysis

- Contrast: asthma minus control.
- Model: ordinary least squares with intercept, disease, centered age, binary sex, and batch. Student t inference uses residual degrees of freedom, gene-specific residual variance, and 95% coefficient CIs.
- This is **not limma empirical Bayes**; R/limma is absent on the build machine. Real high-dimensional microarray conclusions need a validated limma adapter before the proposal's intended study.
- Benjamini–Hochberg adjustment over all discovery genes; select `q <= 0.05`, `|coefficient| >= 0.5`, and bootstrap direction stability `>= 0.8`.
- 200 within-disease-group participant bootstrap resamples. Repeated participants are rejected in this initial protocol, rather than incorrectly treating them as independent; longitudinal/cluster bootstrap is not implemented.
- Rank eligible genes by `0.5 * min(abs(effect), 1) + 0.3 * stability + 0.2 * evidence_completeness`. Evidence completeness is 1 only for valid finite computed rows; data risks that invalidate the design block admission rather than applying an invented penalty. Tie-break on gene ID; lock at most 10.
- Rank-deficient designs, mismatched labels, missing/non-finite values, duplicated IDs, perfectly confounded batch, and shared participants fail admission.
- Discovery and holdout are never jointly normalized. The worker never reads holdout values during discovery.

## Replication and interpretation

Replication reuses the frozen model and candidate directions once. BH is applied to the **entire locked gene family**, including a p-value of 1 for missing genes. Pass requires matching direction and adjusted p <= 0.05. Incompatible or absent evidence is inconclusive; valid nonsignificant or reversed effects are not replicated. Confidence intervals and all failures are reported. Association does not establish causation or a clinical biomarker.

Rust independently recomputes BH, checks finite domains/CI ordering, exact candidate membership, plan/registry hashes, directions, and claimed pass/fail decisions before releasing results. Event and artifact hashes detect accidental/tampered files within this local trust model; they are not digital signatures against a malicious machine owner.

## Exploratory gene sets

Weighted preranked enrichment score on the OLS t-statistic, gene-label permutation null (200 permutations), sign-specific normalized enrichment score, empirical p-values, BH across supplied sets, and leading-edge genes. These are small **synthetic teaching gene sets**, not curated biological pathways. Gene-label permutations do not model gene correlation. This is an exploratory preranked enrichment implementation, **not the full GSEA software or limma-moderated t GSEA**, and pathways are not independently replicated in v0.1.

## Evaluation

The synthetic benchmark creates 24 tasks (8 signal, 8 null, 8 data-error tasks), records task oracles outside agent input, and reports precision/recall, null false-claim rate, error detection, candidate replication yield, duration, and failures. Offline deterministic arm comparisons cannot establish H1/H2; LLM superiority is left unclaimed. The requested 288-run controlled study, task-level CIs, budget-matched live arms, real GEO validation, and two-person user study remain future research, explicitly tracked in `docs/roadmap.md`.
