#!/usr/bin/env python3
"""Verify literature HTTP contracts against the running local server (uses public APIs)."""

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    parser.add_argument("--output", default="docs/evidence/literature-smoke.json")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]

    def request(path, body=None, expected=200):
        req = Request(
            args.url + "/api/literature" + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=75) as response:
                status, content, headers = response.status, response.read(), dict(response.headers)
        except HTTPError as exc:
            status, content, headers = exc.code, exc.read(), dict(exc.headers)
        assert status == expected, (path, status, content[:300])
        return json.loads(content), headers

    request("/plan", {"condition": "asthma", "max_pages": 3}, 422)
    request("/plan", {"condition": "Diagnose my asthma"}, 422)
    reviewed, _ = request(
        "/plan", {"condition": "asthma", "intervention": "inhaled corticosteroids"}
    )
    submission = {"plan": reviewed["query_plan"], "plan_sha256": reviewed["plan_sha256"]}
    request("/searches", submission | {"plan_sha256": "stale"}, 409)
    job, _ = request("/searches", submission, 202)
    base = "/searches/" + job["id"]
    request(base + "/download", expected=409)
    request("/searches", submission, 429)
    request("/plan", {"condition": "asthma"}, 429)
    deadline = time.monotonic() + 80
    while True:
        detail, _ = request(base)
        if detail["job"]["status"] != "searching":
            break
        assert time.monotonic() < deadline, "Literature job exceeded deadline"
        time.sleep(0.25)
    result = detail["result"]
    assert result is not None and result["status"] in ("ok", "partial", "unavailable"), detail
    assert result["query_plan"] == submission["plan"]
    assert result["plan_sha256"] == submission["plan_sha256"]
    assert not result["llm_used"] and result["untrusted_content"]
    exported, headers = request(base + "/download")
    assert exported["result"] == result
    assert "attachment" in headers.get("content-disposition", "")
    directory = root / "runtime/literature" / job["id"]
    assert (
        hashlib.sha256((directory / "search.json").read_bytes()).hexdigest()
        == detail["job"]["result_sha256"]
    )
    assert (
        json.loads((directory / "normalized_sources.json").read_text())
        == exported["normalized_sources"]
    )
    # Only this script's newly created job is altered; always restore the original bytes.
    tamper_checks = []
    for name in ("plan.json", "search.json", "normalized_sources.json"):
        path = directory / name
        original = path.read_bytes()
        try:
            path.write_bytes(b"{}")
            request(base, expected=409)
            request(base + "/download", expected=409)
            tamper_checks.append(name)
        finally:
            path.write_bytes(original)
    restored, _ = request(base)
    assert restored == detail
    history, _ = request("/searches")
    assert any(item["id"] == job["id"] for item in history["searches"])
    example, _ = request("/example")
    assert example["example"] and len(example["records"]) == 4
    evidence = {
        "at": datetime.now(UTC).isoformat(),
        "passed": True,
        "search_id": job["id"],
        "status": result["status"],
        "records": len(result["records"]),
        "providers": [
            {k: p[k] for k in ("provider", "status", "result_count", "error_code")}
            for p in result["providers"]
        ],
        "http_checks": [
            "invalid limits rejected",
            "clinical request rejected",
            "stale plan rejected",
            "concurrent searches serialized",
            "preview serialized with search",
            "early export rejected",
            "download includes original normalized source records",
            "history and saved example available",
        ],
        "tamper_rejected_and_restored": tamper_checks,
    }
    Path(args.output).write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
