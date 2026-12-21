# OpenQuest public indexes

Select a provider for each branch under Plan, save and run the branch. General plans use topic keywords for the initial route. Medical plans retain Europe PMC and ClinicalTrials.gov. The AI can revise branches using the same provider list. The separate legacy PubMed search requires `NCBI_CONTACT_EMAIL`.

## Live checks on 15 December 2026

Each successful case returned eight normalized records with titles, HTTPS source links, work IDs and provenance. These checks measured retrieval at the time of the request. They do not measure scientific quality or long-term availability.

| Index | Input | Observed result |
|---|---|---|
| OpenAIRE Graph | asthma | 8 publications, including `10.2139/ssrn.6905772` |
| DOAJ | asthma | 8 journal articles. A separate `urban cooling` search timed out and Crossref returned 8. |
| DataCite | asthma | 8 dataset records, including `10.5281/zenodo.25191290` |
| OpenCitations | `references 10.1038/nature12373` | 8 outgoing links resolved through Crossref |
| OpenCitations | `citations 10.1038/nature12373` | 8 incoming links resolved through Crossref |
| bioRxiv | `2025-01-01` | 8 preprints |
| medRxiv | `2025-01-01` | 8 preprints |
| DBLP | medical AI | HTTP 202 with a browser challenge. OpenAIRE returned 8 on the fallback attempt. |
| BioStudies | asthma | 8 study records including `S-EPMC6019174` |
| Crossref | asthma | 8 publications |
| arXiv | graph learning | 8 preprints |
| Europe PMC | asthma | Two timeouts followed by 8 records including PMID 43170605 |
| ClinicalTrials.gov | asthma | 8 registrations including NCT00005475 |
| PubMed (legacy) | asthma | Direct ESearch and EFetch returned HTTP 200. The application parser accepted 8 records with matching PMIDs. The legacy workflow requires contact information. |

For bioRxiv and medRxiv, enter a date in UTC, optionally followed by keywords. Keywords alone search the first feed page of the last seven calendar days. The adapter filters this page locally and caps output at eight. A zero here cannot rule out matches on later pages. The citation adapter selects up to eight linked DOIs and keeps the directed edges alongside Crossref metadata. Results lacking a resolvable DOI can be missed.

Temporary errors can trigger one additional attempt. DBLP, Crossref and arXiv use OpenAIRE. OpenAIRE and DOAJ use Crossref. Europe PMC uses DOAJ. Each attempt consumes an action and search. Specialized feeds, trials, datasets, study records and citation edges have no automatic substitutions. Publication types and access may differ between indexes.

Run `uv run python scripts/check_indexes.py` for a fresh check. It exits with a nonzero status if any case returns no usable records. `uv run python scripts/check_nvidia.py` checks streamed JSON and the returned model ID. Both the NVIDIA check and a separate live ARCHIVIST turn with a synthetic plan passed. In a two-turn Python test on urban cooling, NVIDIA selected OpenAIRE first, received metadata for eight results and then selected DataCite, which returned eight dataset records. The harness restricted the model to two predefined branches. The test ended before report generation.
