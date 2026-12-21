#!/usr/bin/env python3
"""Build a clearly labeled saved example from recorded successful public metadata calls."""

import json
from pathlib import Path

from genesis_science.literature_records import record

ROOT = Path(__file__).resolve().parents[1]


def main():
    run = json.loads((ROOT / "docs/evidence/literature-live.json").read_text())
    crossref = json.loads((ROOT / "docs/evidence/crossref-live.json").read_text())
    if crossref["status"] != "ok":
        raise RuntimeError("A verified Crossref lookup is required to curate this example")
    records = run["records"][:3]
    method = record(
        "crossref", crossref, crossref["provenance"], crossref["title"][0],
        "https://doi.org/10.1093/nar/gkv007", doi=crossref["doi"], year=2015,
        publication_type=["Journal article"],
    )
    records.insert(0, method)
    for item in records:
        item["query_run_id"] = "saved-example-2026-12-06"
        item["original_origin"] = item["origin"]
        item["origin"] = "saved_example"
        # The shipped example uses minimal metadata and source links, not copied abstracts.
        item["abstract"] = None
        item["access_level"] = "metadata"
        item["eligibility_summary"] = None
    run.update(
        run_id="saved-example-2026-12-06", records=records,
        example=True, example_description="Curated metadata from actual public API checks. "
        "The limma methods reference is a separate known-DOI lookup, not an asthma query hit.",
    )
    run["limitations"].insert(0, run["example_description"])
    run["limitations"].insert(1, "Four records retained for the saved example; counts describe "
        "the original source calls. Opening this example makes no new external request.")
    run["providers"][-1].update(status="ok", result_count=1, queries=[{
        "branch":"separate_known_doi_check", "query":crossref["doi"]}],
        started_at=crossref["at"], finished_at=crossref["at"])
    (ROOT / "config/literature_example.json").write_text(json.dumps(run,ensure_ascii=False,indent=2))
    print("Saved example: four source-backed metadata records; no model call.")


if __name__ == "__main__":
    main()
