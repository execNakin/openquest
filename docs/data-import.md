# Public-cohort import contract

The web experiment creates synthetic cohorts only. This importer is a separate local utility for already normalized, gene-level public research data. It does not download GEO, admit a real study into the web pipeline, infer independence, or implement limma. Do not supply patient records or personal genetic information.

## Files

The expression CSV has genes in rows and samples in columns. Its first header is exactly `gene`; every remaining column must match the sample metadata order. Values must already be finite normalized log2 expression. Duplicate gene identifiers and unfilled values fail admission.

```csv
gene,PUBLIC_SAMPLE_001,PUBLIC_SAMPLE_002
GENE_A,7.2,7.5
GENE_B,5.1,5.4
```

This two-sample illustration is too small to pass the audit; it documents shape only. The importer needs at least eight independent baseline samples in each group and an identifiable five-column design.

Sample metadata CSV requires these columns:

```csv
sample_id,subject_id,group,phenotype,age,sex,batch
PUBLIC_SAMPLE_001,PUBLIC_SUBJECT_001,control,control,35,0,0
PUBLIC_SAMPLE_002,PUBLIC_SUBJECT_002,asthma,asthma,41,1,1
```

Only these seven columns are retained. `group` and `phenotype` must agree and be `asthma` or `control`. IDs must be nonempty, unique, and non-identifying public research codes. Age is numeric; sex and batch use explicitly documented binary 0/1 encodings in this initial protocol. The current model does not support richer coding, repeated participants or a batch perfectly confounded with phenotype. Removing extra columns is not an anonymization guarantee: source files and IDs must already be suitable public data.

Provenance is a JSON object containing all of:

| Field | Required record |
|---|---|
| `accession`, `source_url`, `downloaded_at` | Actual public source and download time. |
| `license_notes` | Source usage/license terms, including uncertainty. |
| `annotation_version` | Exact annotation release and identifier mapping. |
| `normalization` | Actual preprocessing and transformation steps, independently per cohort. |
| `probe_rule` | Explicit gene/probe aggregation and ambiguity policy. |
| `exclusions` | Actual eligibility/exclusion rule and counts; explicitly record none when none. |
| `tissue` | Exactly `airway epithelium` for this protocol. |
| `scale` | Exactly `log2`. |
| `platform` | Actual platform and documented compatibility. |

Do not invent provenance to satisfy these fields. The importer checks presence and data structure; a researcher must verify whether the descriptions are true and scientifically adequate.

## Run

Keep generated/imported data under `data/cohorts/` or `runtime/`:

```sh
uv run python -m genesis_science.import_cohort \
  --expression data/cohorts/public/expression.csv \
  --samples data/cohorts/public/samples.csv \
  --provenance data/cohorts/public/provenance.json \
  --output data/cohorts/public/cohort.json
```

The JSON output includes `synthetic:false`, provenance, expression and metadata hashes. A successful import means that local structural checks passed. Before a real independent-cohort study, independently verify eligibility, annotation, normalization, covariate validity, platform/tissue compatibility, shared participants and independence. Never jointly normalize discovery with holdout. GSE67472/GSE4302 remain proposed sources; no real GEO result is claimed.
