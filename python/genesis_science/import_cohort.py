"""Local, explicit import of already normalized public gene-level expression."""

import argparse
import csv
from pathlib import Path

from .common import GateError, digest, read_json, write_json
from .data import audit


def import_cohort(expression_path, samples_path, provenance_path, output_path):
    provenance = read_json(provenance_path)
    required = (
        "accession",
        "source_url",
        "downloaded_at",
        "license_notes",
        "annotation_version",
        "normalization",
        "probe_rule",
        "exclusions",
        "tissue",
        "scale",
        "platform",
    )
    if any(key not in provenance or provenance[key] in (None, "") for key in required):
        raise GateError(
            "missing_provenance", "Complete the provenance fields in docs/data-import.md"
        )
    with Path(samples_path).open(newline="") as handle:
        samples = list(csv.DictReader(handle))
    # Only the documented de-identified metadata columns are retained.
    admitted = []
    for row in samples:
        admitted.append(
            {key: row[key] for key in ("sample_id", "subject_id", "group", "phenotype")}
            | {"age": float(row["age"]), "sex": int(row["sex"]), "batch": int(row["batch"])}
        )
    with Path(expression_path).open(newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        if header[0] != "gene" or header[1:] != [s["sample_id"] for s in admitted]:
            raise GateError("sample_order", "Expression header must match metadata sample order")
        rows = list(reader)
    cohort = {
        "cohort_id": provenance["accession"],
        "synthetic": False,
        "scale": provenance["scale"],
        "tissue": provenance["tissue"],
        "platform": provenance["platform"],
        "genes": [r[0] for r in rows],
        "samples": admitted,
        "expression": [
            list(map(float, column)) for column in zip(*(r[1:] for r in rows), strict=True)
        ],
        "provenance": provenance,
        "source_sha256": {"expression": digest(expression_path), "metadata": digest(samples_path)},
    }
    audit(cohort)
    write_json(output_path, cohort)
    return {
        "imported": True,
        "samples": len(admitted),
        "genes": len(rows),
        "note": "Local import only; not admitted for independent real-cohort study",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expression", required=True)
    parser.add_argument("--samples", required=True)
    parser.add_argument("--provenance", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(import_cohort(args.expression, args.samples, args.provenance, args.output))


if __name__ == "__main__":
    main()
