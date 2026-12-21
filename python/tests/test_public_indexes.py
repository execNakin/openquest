"""Synthetic provider fixtures. No live network or model access."""

import httpx
import pytest
from genesis_science.investigation import search
from genesis_science.literature_http import LiteratureHTTP


def lookup(tmp_path, provider, query, handler):
    with LiteratureHTTP(
        tmp_path, anonymous=True, sqlite_cache=True, transport=httpx.MockTransport(handler)
    ) as http:
        return search(dict(provider=provider, query=query), tmp_path, client=http)


def test_cache_reopened_across_workers_and_no_credentials(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        assert "authorization" not in request.headers
        return httpx.Response(
            200,
            json={
                "header": {"numFound": 1},
                "results": [
                    {
                        "mainTitle": "Synthetic example",
                        "id": "fixture",
                        "pids": [{"scheme": "doi", "value": "10.1234/Test"}],
                    }
                ],
            },
        )

    first, second = [lookup(tmp_path, "openaire", "synthetic example", handler) for _ in range(2)]
    assert len(calls) == 1 and second["records"][0]["origin"] == "cache"
    assert first["records"][0]["source_record_url"] == "https://doi.org/10.1234/test"


@pytest.mark.parametrize("provider", ["biorxiv", "medrxiv"])
def test_feed_filter_and_cap(tmp_path, provider):
    def handler(request):
        assert request.url.path.endswith("/2025-01-01/2025-01-01/0/json")
        return httpx.Response(
            200,
            json={
                "messages": [{"status": "ok", "total": "42"}],
                "collection": [
                    {"server": provider, "title": "Synthetic sensors", "doi": "10.1234/test"},
                    {"title": "unrelated"},
                ],
            },
        )

    result = lookup(tmp_path, provider, "2025-01-01 sensors", handler)
    assert result["capped"] and len(result["records"]) == 1
    assert result["records"][0]["evidence_type"] == "preprint"


def test_citations_restrict_direction_and_preserve_retraction(tmp_path):
    def handler(request):
        if request.url.host == "api.opencitations.net":
            return httpx.Response(
                200,
                json=[
                    {"oci": "1", "citing": "doi:10.1234/seed", "cited": "doi:10.1234/target"},
                    {"oci": "2", "citing": "doi:10.1234/other", "cited": "doi:10.1234/seed"},
                ],
            )
        assert request.url.params["filter"] == "doi:10.1234/target"
        return httpx.Response(
            200,
            json={
                "message": {
                    "items": [
                        {
                            "title": ["Synthetic paper"],
                            "DOI": "10.1234/target",
                            "updated-by": [{"type": "retraction"}],
                        }
                    ]
                }
            },
        )

    result = lookup(tmp_path, "opencitations", "references 10.1234/seed", handler)
    assert len(result["citation_edges"]) == 1
    assert result["records"][0]["integrity_status"] == "retracted"


def test_dblp_single_author_and_browser_challenge(tmp_path):
    def handler(request):
        if request.url.params["q"] == "challenge":
            return httpx.Response(202, text="<html>challenge</html>")
        return httpx.Response(
            200,
            json={
                "result": {
                    "hits": {
                        "@total": "1",
                        "hit": [
                            {
                                "info": {
                                    "key": "conf/test",
                                    "title": "Synthetic example",
                                    "authors": {"author": {"text": "A. Example"}},
                                }
                            }
                        ],
                    }
                }
            },
        )

    assert lookup(tmp_path, "dblp", "challenge", handler)["error_code"] == "http_202"
    assert lookup(tmp_path, "dblp", "example", handler)["records"][0]["authors"] == ["A. Example"]
