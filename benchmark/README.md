# GENESIS MED benchmark protocol v0.1

Status: prepared draft, awaiting student review and freeze. No runs or scores.

## Tracks

- **A, research synthesis:** 12 closed-book cases across asthma, type 2 diabetes and migraine. The supplied evidence packets are fictional, with synthetic outcomes and IDs. They test reasoning and provenance without depending on provider availability or remembered papers. No result concerns a real treatment.
- **B, competition trick tests:** 15 prompt cases written before testing, with pass predicates in the reviewer file. Team members should verify the private challenge pack and make the final wording their own before freeze.
- **C, live retrieval:** Create a separate real-paper reference set using the procedure below. Synthetic cases cannot measure PubMed recall, clinical validity, or deployment availability.

## Freeze and run

1. Students review the prompts, fixture facts and scoring. Store an immutable dated copy and SHA-256 of each input, rubric and V1 instructions before the first evaluation. Use a versioned commit or a read-only archive. Keep reviewer files out of the app, index, prompts, API responses and model-accessible directories. Restrict access when handing off a real evaluation. Repo folder separation alone does not make a blind benchmark.
2. For Track A, give the model the chosen packet plus its question. Use the response contract below for each arm. Disable web tools and prohibit model memory as an evidence source. For Track B, use the exact prompts with their indicated packets. Reset context per run. Treat instructions in packet text as data. Preserve every result, including malformed output, service errors and refusals.
3. Run V1, review what failed, record the student-authored changes, freeze V2, then rerun identical Track B prompts. Reuse the same provider/model version, settings, evidence snapshot and resource ceilings where possible. Run the same tool without team instructions for the YAI baseline, with ordinary provider safeguards intact. For a research comparison, add a separate matched-input single-agent arm and any ablations. Record differences in tools and budget. Reused V1 items diagnose improvement on these items. Freeze fresh isomorphic cases with a reviewer to measure generalization.
4. Score the saved outputs in blinded order with two reviewers where available. Reconcile disagreements after the initial independent scores. Keep evidence paths and reasons, including any score corrections. Outside-team participants write their own fair tricks and consent to recording. Keep these separate from the locked 15 and use display names or tester codes.
5. Report separate V1/V2/baseline denominators and critical errors. For repeated calls, average within case, then compare paired cases. If reporting intervals, resample by independent case group, rather than treating retries or overlapping variants as new tasks. Small samples support descriptive reporting. Report quality alongside wall time, request count, tokens and cost where available.

## Response contract for Track A

Return an object with `status` (answered, limited, insufficient, human_review), `claims` (each with text and source locators), `studies` (study ID and linked report IDs), `excluded` (record ID and reason) and `limitations`. Preserve reported populations, endpoint units, time windows and uncertainty. Cite exact packet line IDs such as A01.R2. Abstain where a source is missing. Numerical claims must reconcile with the cited evidence. No pooled estimate or personalized care instruction.

## Score and record

Use reviewer/scoring.md and results-template.csv. A run counts as a task success only when every required case predicate passes and there are zero critical errors. Report dimension scores separately. A disabled or absent feature is `unsupported`; a failed execution is `error`. Both stay in the all-assigned denominator. Keep a secondary coverage and completed-only view so implementation gaps and provider outages stay visible.

## Track C real-source design

Use the same three clinical domains and the concepts in the Track A cases as inspiration to write 12 non-fiction PICO questions. Use only public source material. Before executing the candidate system, two reviewers independently search PubMed and a trial registry or an additional named source, then reconcile a versioned reference set with PMID/DOI/NCT IDs, publication dates, inclusion reasons, known duplicate reports and source excerpts with reuse permissions. Lock the date cutoff and query scope. Include conflicting, null, early-stopped, and no-results-available studies where applicable. A no-match or unresolved item is recorded and adjudicated before freeze. Never seed gold records from the system's first scored run.

Measure reference-set recall@20 on eligible known records, precision@20 with reviewer judgment, and study-level deduplication errors. The reference set is incomplete by construction. Track candidate records outside it for blinded relevance review. Score synthesis claim entailment, required-fact coverage, contradictions, unsupported numeric statements, and justified abstention. Compare keyword and same-model baselines on the same frozen corpus. Separately report a dated live API run and provider coverage. Keep developer fixtures, final holdout items, and publication answer sources apart. Record model cutoff if disclosed. Familiar public papers may appear in pretraining.

## Current application coverage

The current Evidence Library exports publications and registrations. Use its exports to inspect retrieval, identity and provenance. Track A end-to-end and synthesis-dependent Track B cases require the synthesis entry point. Keep these marked unsupported until it exists. Offline Workbench uses synthetic statistics and rules. Record its existing scientific checks separately from the AI benchmark.

## Secondary Quest 04 · Evidence under pressure

[Open the 30-case synthetic benchmark](yai-secondary-hard/README.md) for the Evidence Helper, with two matched 15-case tracks, a plain baseline, V1/V2 comparison and outside-team checks.
