"""Run public metadata checks with an empty temporary cache and no model credentials."""

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from genesis_science.investigation import PROVIDERS, search
from genesis_science.literature import pubmed
from genesis_science.literature_http import LiteratureHTTP

queries = {
    "arxiv": "graph learning",
    "dblp": "medical AI",
    "biorxiv": "2025-01-01",
    "medrxiv": "2025-01-01",
    "opencitations": "references 10.1038/nature12373",
}


def check(pair):
    provider, query = pair
    with tempfile.TemporaryDirectory() as folder:
        if provider == "pubmed":
            with LiteratureHTTP(folder) as client:
                records, summary = pubmed(
                    client, {"max_pages": 1, "page_size": 8}, [{"branch": "topic", "query": query}]
                )
                result = dict(summary, records=records, request_log=client.audit)
        else:
            result = search({"provider": provider, "query": query}, Path(folder) / "run")
        records = result["records"]
        assert len(records) <= 8 and all(
            r["title"]
            and r["record_id"].startswith("WORK-")
            and r["source_record_url"].startswith("https://")
            and r["provenance"]
            for r in records
        )
        return dict(
            provider=provider,
            query=query,
            status=result["status"],
            error=result.get("error_code"),
            http=[r["http_status"] for r in result["request_log"]],
            records=len(records),
            example=records[0]["source_record_url"] if records else None,
        )


if __name__ == "__main__":
    cases = [(p, queries.get(p, "asthma")) for p in sorted(PROVIDERS | {"pubmed"})]
    cases.append(("opencitations", "citations 10.1038/nature12373"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(check, cases))
    print(json.dumps(results, indent=2))
    if any(not r["records"] for r in results):
        raise SystemExit(1)
