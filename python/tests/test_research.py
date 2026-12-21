"""Bounded public tools: no credentials, real text boundaries and honest access labels."""

import json
import time

import httpx
import pytest
from genesis_science.literature_http import LiteratureHTTP, SourceError
from genesis_science.literature_records import europe_record, trial_record
from genesis_science.research import open_paper, search

META = {"origin": "live", "retrieved_at": "2026-12-07T00:00:00+00:00"}
PAPER = {
    "source": "MED",
    "id": "123",
    "pmid": "123",
    "pmcid": "PMC123",
    "title": "Public research fixture",
    "doi": "10.1234/fixture",
    "pubYear": "2026",
    "isOpenAccess": "Y",
    "abstractText": "An actual source abstract.",
}
LICENSE = "https://creativecommons.org/licenses/by/4.0/"


def article(*, license_url=LICENSE, pmc="123", body="Observed source text."):
    return f'''<article xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta>
    <article-id pub-id-type="pmc">{pmc}</article-id><permissions>
    <license><license-p><ext-link xlink:href="{license_url}">Reuse license</ext-link></license-p>
    </license></permissions><abstract><p>XML source abstract.</p></abstract>
    </article-meta></front><body><sec><title>Results</title><p>{body}</p></sec></body></article>'''.encode()


def client(tmp_path, handler):
    return LiteratureHTTP(
        tmp_path / "cache",
        transport=httpx.MockTransport(handler),
        sleeper=lambda _: None,
        anonymous=True,
        budget=8,
    )


def test_search_ignores_all_credentials_and_saves_no_scientific_artifacts(tmp_path, monkeypatch):
    for name in ("NCBI_CONTACT_EMAIL", "CROSSREF_CONTACT_EMAIL", "NCBI_API_KEY"):
        monkeypatch.setenv(name, "private-contact@example.org")
    calls = []

    def handler(request):
        calls.append(request)
        assert "@" not in request.headers["User-Agent"]
        assert not {"email", "mailto", "api_key"}.intersection(request.url.params)
        assert request.url.host != "eutils.ncbi.nlm.nih.gov"
        if request.url.host == "clinicaltrials.gov":
            return httpx.Response(200, json={"studies": []})
        if request.url.host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": PAPER["doi"],
                        "title": [PAPER["title"]],
                        "published": {"date-parts": [[2026]]},
                    }
                },
            )
        return httpx.Response(200, json={"hitCount": 1, "resultList": {"result": [PAPER]}})

    with client(tmp_path, handler) as http:
        result = search({"condition": "asthma"}, tmp_path / "run", client=http)
    assert result["status"] == "ok" and result["access_mode"] == "public_no_credentials"
    assert {p["provider"] for p in result["providers"]} == {
        "europe_pmc",
        "clinical_trials",
        "crossref",
    }
    assert result["records"][0]["doi_verification"]["status"] == "matched"
    assert result["normalized_sources"] and len(calls) == 3
    assert not (tmp_path / "run").exists()
    assert "private-contact" not in json.dumps(result)


@pytest.mark.parametrize(
    "query",
    [
        {"condition": "asthma", "url": "http://localhost"},
        {"condition": "patient record"},
        {"condition": "a@b.org"},
    ],
)
def test_search_rejects_arbitrary_or_private_inputs(tmp_path, query):
    with pytest.raises((SourceError, ValueError)):
        search(query, tmp_path)


def test_full_text_has_identity_license_paragraphs_and_no_raw_cache(tmp_path):
    with client(tmp_path, lambda _: httpx.Response(200, content=article())) as http:
        result = open_paper(europe_record(PAPER, META), tmp_path, client=http)
    assert result["access_level"] == "full_text" and result["full_text_retrieved"]
    assert result["license"]["url"] == LICENSE
    assert result["passages"][-1] == {
        "locator": "body/p2",
        "section": "Results",
        "text": "Observed source text.",
    }
    assert len(result["full_text_provenance"]["raw_payload_sha256"]) == 64
    assert not list((tmp_path / "cache").glob("*.json"))
    assert result["request_log"][0]["endpoint"] == "PMC123/fullTextXML"


@pytest.mark.parametrize("remaining", [25, 2])
def test_full_text_waits_for_slow_source_within_remaining_job_budget(tmp_path, remaining):
    def handler(request):
        timeout = request.extensions["timeout"]
        if remaining == 25:
            assert timeout["read"] == 20
            assert timeout["connect"] == 4
        else:
            assert 0 < timeout["read"] <= remaining
            assert 0 < timeout["connect"] <= remaining
        return httpx.Response(200, content=article())

    with client(tmp_path, handler) as http:
        http.deadline = time.monotonic() + remaining
        result = open_paper(europe_record(PAPER, META), tmp_path, client=http)
    assert result["access_level"] == "full_text"
    assert http.counts["europe_pmc"] == 1
    assert not list((tmp_path / "cache").glob("*.json"))


@pytest.mark.parametrize(
    "payload, status",
    [
        (article(pmc="999"), "article_identity_mismatch"),
        (article(license_url="https://example.org/license"), "reuse_license_unconfirmed"),
        (
            article(license_url="https://creativecommons.org.evil.org/licenses/by/4.0/"),
            "reuse_license_unconfirmed",
        ),
        (article(body=""), "no_readable_passages"),
        (b"<article>&unclosed", "malformed_xml"),
        (
            b'<!DOCTYPE x [<!ENTITY x SYSTEM "file:///etc/passwd">]><article>&x;</article>',
            "malformed_xml",
        ),
    ],
)
def test_full_text_failure_preserves_actual_abstract_without_claiming_reading(
    tmp_path, payload, status
):
    with client(tmp_path, lambda _: httpx.Response(200, content=payload)) as http:
        result = open_paper(europe_record(PAPER, META), tmp_path, client=http)
    assert result["full_text_status"] == status
    assert result["access_level"] == "abstract" and not result["full_text_retrieved"]
    assert result["passages"][0]["text"] == PAPER["abstractText"]


def test_closed_retracted_and_registry_records_do_not_fetch_full_text(tmp_path):
    def no_request(_):
        raise AssertionError("Ineligible records must not make network requests")

    with client(tmp_path, no_request) as http:
        closed = open_paper(
            europe_record(PAPER | {"isOpenAccess": "N"}, META), tmp_path, client=http
        )
        retracted = open_paper(
            europe_record(
                PAPER
                | {
                    "pubTypeList": {"pubType": ["Retracted Publication"]},
                },
                META,
            ),
            tmp_path,
            client=http,
        )
        registry = open_paper(
            trial_record(
                {
                    "protocolSection": {
                        "identificationModule": {
                            "nctId": "NCT01234567",
                            "briefTitle": "A trial plan",
                        },
                    },
                    "hasResults": False,
                },
                META,
            ),
            tmp_path,
            client=http,
        )
    assert closed["access_level"] == "abstract"
    assert retracted["full_text_status"] == "excluded_retracted" and not retracted["passages"]
    assert registry["access_level"] == "registry"
    assert registry["registry"]["results_available"] is False


def test_anonymous_transport_refuses_credentials_before_request(tmp_path):
    with client(tmp_path, lambda _: pytest.fail("Credentials must not be transmitted")) as http:
        for provider, params in (("pubmed", {}), ("crossref", {"mailto": "private@example.org"})):
            with pytest.raises(SourceError, match="credentials_not_allowed"):
                http.get(provider, "search", params)
