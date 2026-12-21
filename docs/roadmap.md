# Unperformed research and remaining limitations

This page distinguishes a working local software demonstration from the proposal's research evaluation. Passing technical checks cannot close these research questions.

## Before a real-cohort study

The default UI is a medical literature research workspace; general investigations remain available. The real-cohort requirements below apply to the preserved computational extension. Literature synthesis does not perform the proposal's empirical evaluation.

- Obtain suitable public, non-identifying gene-level cohorts; verify eligibility, independent participants, tissue/platform compatibility, annotation and preprocessing provenance.
- Implement and validate an R/limma adapter before claiming limma empirical-Bayes analysis. Preserve separate normalization and a genuinely sequestered holdout.
- Replace synthetic teaching gene sets with licensed, versioned biological sets and a validated enrichment protocol that addresses correlation and the intended null model.
- Conduct domain review of effect definitions, covariates, multiplicity, missingness, sample size and uncertainty. None of the current outputs establishes a clinical biomarker or causality.

## Proposal hypotheses

H1/H2/H3 remain untested. The completed 24-task synthetic benchmark is one deterministic Python-tool arm, with no causal comparison of agent architectures. Precision/recall use injected truth; the top-10 cap limits recall of 15 injected genes. Zero observed final null claims is not a population guarantee.

The proposed 288-run study still needs a frozen protocol, budget-matched single-model and multi-role arms, controlled model versions, held-out tasks, task-level uncertainty intervals, power/error analysis and full failed-run accounting. Live planning/critic acceptance tests demonstrate transport and workflow behavior only.

Two-person user testing, participant feedback, team decisions and individual reflections have not been supplied or performed. Team identity/division, submission details and original conversation export need the actual team's review. `processlog.md` leaves those fields open instead of fabricating them.

## External integrations

General research currently implements anonymous Crossref search, arXiv abstracts, Europe PMC and ClinicalTrials.gov plus eligible licensed PMC paragraphs. Patent, dataset, arbitrary web, PDF, complete integrity monitoring and semantic citation-entailment adapters remain unavailable. Coverage counts and exact-quote checks do not constitute a systematic review, novelty search or validation of an idea. Broader relevance assessment and real-user evaluation remain research work.

PubMed live acceptance needs a real project contact email. Europe PMC returned 10 records in the final HTTP smoke after earlier timeouts; ongoing availability depends on provider/network conditions. AstraSol chat SSE conversion was observed to lose split events; the explicit native Responses option preserves strict completion validation and completed both live roles in the app. No modification of the separate gateway was made here. Provider availability is not promised by adapter unit tests.

Optional terminology, citation/integrity, regulatory and repository integrations listed in `docs/sources.md` remain omitted beyond the implemented licensed PMC opener. Medical appraisals and hypothesis comparisons are model interpretations, not formal evidence grades, treatment comparisons or clinical decision support.

## Before any multi-user deployment

The current server binds to loopback with no user authentication. Public deployment would require authenticated authorization, independently isolated holdout storage, OS/resource/network isolation, service security review, operational backups, retention rules and monitored dependencies. The existing hash inventory is not a signature against the local machine owner. No public deployment, publication or external project upload is part of this delivery.
