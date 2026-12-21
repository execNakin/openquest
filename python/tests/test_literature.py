"""Contract tests for provenance, failure isolation, paging and conservative identity."""

import json

import httpx
import pytest
from genesis_science.common import GateError
from genesis_science.literature import (
    clinical_trials,
    crossref_lookup,
    europe_pmc,
    preview,
    pubmed,
    search_literature,
    validate_plan,
)
from genesis_science.literature_http import LiteratureHTTP, SourceError
from genesis_science.literature_records import (
    deduplicate,
    europe_record,
    normalize_doi,
    pubmed_records,
    trial_record,
    validate_citations,
)

META = {"origin": "live", "retrieved_at": "2026-12-06T00:00:00+00:00"}
PAPER = {
    "source": "MED",
    "id": "25605792",
    "pmid": "25605792",
    "pmcid": "PMC4402510",
    "doi": "10.1093/nar/gkv007",
    "title": "Example research article",
    "pubYear": "2015",
    "authorString": "Smith AB, Jones C",
    "pubTypeList": {"pubType": ["Journal Article"]},
}
XML = b"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>25605792</PMID><Article>
<ArticleTitle>Example research article</ArticleTitle><Journal><Title>Journal</Title>
<JournalIssue><PubDate><Year>2015</Year></PubDate></JournalIssue></Journal>
<Abstract><AbstractText Label="METHODS">A &amp; B</AbstractText>
<AbstractText Label="RESULTS">No benefit.</AbstractText></Abstract>
<AuthorList><Author><LastName>Smith</LastName><Initials>AB</Initials></Author></AuthorList>
<PublicationTypeList><PublicationType>Journal Article</PublicationType></PublicationTypeList>
<DataBankList><DataBank><DataBankName>ClinicalTrials.gov</DataBankName><AccessionNumberList>
<AccessionNumber>NCT01234567</AccessionNumber></AccessionNumberList></DataBank></DataBankList>
</Article></MedlineCitation><PubmedData><ArticleIdList>
<ArticleId IdType="doi">10.1093/nar/gkv007</ArticleId>
<ArticleId IdType="pmc">PMC4402510</ArticleId></ArticleIdList>
</PubmedData></PubmedArticle></PubmedArticleSet>"""
TRIAL = {
    "protocolSection": {
        "identificationModule": {"nctId": "NCT01234567", "briefTitle": "Example research article"},
        "statusModule": {"overallStatus": "TERMINATED"},
        "designModule": {"studyType": "INTERVENTIONAL"},
    },
    "hasResults": False,
}


def client(tmp_path, handler, **kwargs):
    return LiteratureHTTP(
        tmp_path / "cache", transport=httpx.MockTransport(handler), sleeper=lambda _: None, **kwargs
    )


def test_preview_is_deterministic_and_keeps_broad_query():
    result = preview(
        {
            "condition": "type 2 diabetes",
            "condition_synonyms": ["T2D"],
            "intervention": "metformin",
            "outcome": "mortality",
            "date_from": 2010,
        }
    )
    assert result == preview(result["query_plan"])
    broad = result["queries"]["pubmed"][1]["query"]
    assert "metformin" not in broad and "mortality" not in broad and "MeSH Terms" in broad
    assert '"metformin"[Title/Abstract]' in result["queries"]["pubmed"][0]["query"]
    assert result["queries"]["clinical_trials"][0]["query"]["query.intr"] == '"metformin"'


@pytest.mark.parametrize(
    "change",
    [
        {"page_size": 100},
        {"max_pages": True},
        {"date_from": 2026, "date_to": 2020},
        {"unknown": "value"},
        {"condition": "patient record"},
        {"condition_synonyms": "asthma"},
        {"language": "english OR *"},
        {"condition": "test@example.org"},
    ],
)
def test_invalid_search_plans_are_rejected(change):
    with pytest.raises(GateError):
        validate_plan({"condition": "asthma"} | change)


@pytest.mark.parametrize(
    "raw, expected",
    [
        (" https://doi.org/10.1234%2FABC%252F.", "10.1234/abc%2f."),
        ("doi:10.1234/ABC?x#y;", "10.1234/abc?x#y;"),
        ("10.1234/ends.)", "10.1234/ends.)"),
        ("not a doi", None),
    ],
)
def test_doi_normalization_preserves_punctuation_and_decodes_once(raw, expected):
    assert normalize_doi(raw) == expected


def test_pubmed_structured_abstract_and_study_link():
    records, excluded = pubmed_records(XML, META)
    assert not excluded
    article = records[0]
    assert article["abstract"] == "METHODS: A & B\nRESULTS: No benefit."
    assert article["study_id"] == "NCT01234567" and article["doi"] == PAPER["doi"]
    assert article["study_design"] is None  # Never infer from a title or generic type.


def test_external_xml_entities_cannot_be_expanded():
    malicious = b'<!DOCTYPE x [<!ENTITY secret SYSTEM "file:///etc/passwd">]><PubmedArticleSet>&secret;</PubmedArticleSet>'
    with pytest.raises(SourceError, match="malformed_xml"):
        pubmed_records(malicious, META)


def test_dedup_preserves_trial_and_separate_report_versions():
    article = europe_record(PAPER, META)
    pubmed_article = pubmed_records(XML, META)[0][0]
    trial = trial_record(TRIAL, META)
    preprint = europe_record(
        PAPER | {"source": "PPR", "id": "PPR1", "pubTypeList": {"pubType": ["Preprint"]}}, META
    )
    records, links = deduplicate([article, pubmed_article, trial, preprint])
    assert len(records) == 3 and len({r["record_id"] for r in records}) == 3
    assert len(records[0]["provenance"]) == 2
    assert any(link["relationship"] == "report_of_registered_study" for link in links)
    assert trial["results_available"] is False
    assert trial["outcomes"] == [] and trial["study_status"] == "TERMINATED"


def test_conflicting_identifiers_do_not_merge_on_title():
    first = europe_record(PAPER, META)
    second = europe_record(PAPER | {"doi": "10.1234/other", "pmid": "99", "pmcid": "PMC99"}, META)
    assert len(deduplicate([first, second])[0]) == 2


def test_integrity_screen_and_citation_ids():
    record = europe_record(PAPER | {"pubTypeList": {"pubType": ["Retracted Publication"]}}, META)
    assert record["integrity_status"] == "retracted"
    for citations in ([record["record_id"]], ["invented"], "not a list"):
        with pytest.raises(SourceError, match="invalid_citation_id"):
            validate_citations(citations, {"records": [record]})
    record["integrity_status"] = "unconfirmed"
    assert validate_citations([record["record_id"]], {"records": [record]})


def test_retry_cache_and_credentials_are_not_in_audit(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return (
            httpx.Response(429, headers={"Retry-After": "0"})
            if len(calls) == 1
            else httpx.Response(200, json={"ok": True})
        )

    with client(tmp_path, handler) as http:
        params = {"api_key": "private", "email": "contact@example.org", "term": "asthma"}
        assert http.json("pubmed", "esearch.fcgi", params)[0] == {"ok": True}
        assert http.json("pubmed", "esearch.fcgi", params)[1]["origin"] == "cache"
        assert len(calls) == 2 and http.counts["pubmed"] == 2
        serialized = json.dumps(http.audit)
        assert "private" not in serialized and "contact@example.org" not in serialized
        assert "private" not in next((tmp_path / "cache").glob("*.json")).read_text()


def test_etag_revalidation_and_no_store(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                200, json={"value": 1}, headers={"ETag": "abc", "Cache-Control": "max-age=0"}
            )
        assert request.headers["If-None-Match"] == "abc"
        return httpx.Response(304)

    with client(tmp_path, handler) as http:
        http.json("crossref", "works/test")
        assert http.json("crossref", "works/test")[1]["origin"] == "cache_revalidated"
    with client(
        tmp_path / "other",
        lambda _: httpx.Response(200, json={}, headers={"Cache-Control": "no-store"}),
    ) as http:
        http.json("crossref", "works/test")
        assert not list((tmp_path / "other").glob("cache/*.json"))


@pytest.mark.parametrize("status", [400, 404, 401])
def test_non_transient_errors_are_not_retried(tmp_path, status):
    with client(tmp_path, lambda _: httpx.Response(status)) as http:
        with pytest.raises(SourceError, match=f"http_{status}"):
            http.get("crossref", "works/test")
        assert http.counts["crossref"] == 1


def test_timeout_budget_and_retry_after_are_bounded(tmp_path):
    with client(tmp_path, lambda _: httpx.Response(503), budget=2) as http:
        with pytest.raises(SourceError, match="call_budget"):
            http.get("crossref", "works/test")
        assert http.counts["crossref"] == 2
    with client(
        tmp_path / "later", lambda _: httpx.Response(429, headers={"Retry-After": "600"})
    ) as http:
        with pytest.raises(SourceError, match="retry_after_exceeds_budget"):
            http.get("crossref", "works/test")

    def timeout(_):
        raise httpx.ReadTimeout("Do not display a URL or key")

    with client(tmp_path / "timeout", timeout) as http:
        with pytest.raises(SourceError, match="timeout"):
            http.get("pubmed", "efetch.fcgi")


def test_second_pages_and_partial_source_failure_preserve_records(tmp_path, monkeypatch):
    monkeypatch.delenv("NCBI_CONTACT_EMAIL", raising=False)
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "clinicaltrials.gov":
            return httpx.Response(503)
        if request.url.host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": PAPER["doi"],
                        "title": [PAPER["title"]],
                        "published": {"date-parts": [[2015]]},
                    }
                },
            )
        cursor = request.url.params["cursorMark"]
        item = (
            PAPER
            if cursor == "*"
            else PAPER | {"doi": "10.1234/second", "id": "99", "pmid": "99", "pmcid": "PMC99"}
        )
        return httpx.Response(
            200,
            json={
                "hitCount": 2,
                "resultList": {"result": [item]},
                "nextCursorMark": "second" if cursor == "*" else "second",
            },
        )

    with client(tmp_path, handler) as http:
        run = search_literature(
            {"condition": "asthma", "max_pages": 2}, tmp_path / "job", "test-run", client=http
        )
    assert len(run["records"]) == 2 and run["status"] == "partial"
    assert run["providers"][1]["error_code"] == "contact_required"
    assert run["providers"][2]["status"] == "unavailable"
    assert len(run["providers"][0]["pages"]) == 2
    assert any("cursorMark=second" in url for url in seen)
    assert run["records"][0]["doi_verification"]["status"] == "matched"


def test_empty_success_is_distinct_from_failed_source(tmp_path):
    with client(
        tmp_path, lambda _: httpx.Response(200, json={"resultList": {"result": []}, "hitCount": 0})
    ) as http:
        records, summary = europe_pmc(
            http, validate_plan({"condition": "asthma"}), [{"branch": "broad", "query": "asthma"}]
        )
        assert (
            not records and summary["status"] == "ok" and summary["total_available"] == {"broad": 0}
        )
    with client(tmp_path / "bad", lambda _: httpx.Response(200, content=b"not json")) as http:
        records, summary = europe_pmc(
            http, validate_plan({"condition": "asthma"}), [{"branch": "broad", "query": "asthma"}]
        )
        assert not records and summary["status"] == "unavailable"


def test_pubmed_calls_batch_fetch_with_real_contact_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("NCBI_CONTACT_EMAIL", "project@example.org")

    def handler(request):
        assert request.url.params["tool"] == "genesis_med"
        assert request.url.params["email"] == "project@example.org"
        if request.url.path.endswith("efetch.fcgi"):
            assert request.url.params["id"] == "25605792"
            return httpx.Response(200, content=XML)
        return httpx.Response(
            200,
            json={
                "esearchresult": {
                    "count": "1",
                    "idlist": ["25605792"],
                    "querytranslation": "source translation",
                }
            },
        )

    with client(tmp_path, handler) as http:
        records, summary = pubmed(
            http, validate_plan({"condition": "asthma"}), [{"branch": "broad", "query": "asthma"}]
        )
        assert summary["status"] == "ok" and len(records) == 1
        assert summary["pages"][0]["query_translation"] == "source translation"


def test_trial_paging_missing_outcomes_and_unknown_results(tmp_path):
    def handler(request):
        second = "pageToken" in request.url.params
        trial = json.loads(json.dumps(TRIAL))
        if second:
            trial["protocolSection"]["identificationModule"]["nctId"] = "NCT11111111"
            trial.pop("hasResults")
        return httpx.Response(
            200, json={"studies": [trial], "nextPageToken": None if second else "page2"}
        )

    with client(tmp_path, handler) as http:
        records, summary = clinical_trials(
            http,
            validate_plan({"condition": "asthma", "max_pages": 2}),
            [{"query": {"query.cond": "asthma"}}],
        )
        assert len(records) == 2 and summary["pages"][1]["page_token"] == "page2"
        assert records[1]["results_available"] is None and records[1]["outcomes"] == []


def test_crossref_does_not_accept_a_different_doi(tmp_path):
    with client(
        tmp_path, lambda _: httpx.Response(200, json={"message": {"DOI": "10.1234/wrong"}})
    ) as http:
        with pytest.raises(SourceError, match="doi_metadata_mismatch"):
            crossref_lookup(http, PAPER["doi"])


def test_malformed_title_and_publication_types_are_excluded(tmp_path):
    items = [
        PAPER | {"title": {"fabricated": "not a title"}},
        PAPER | {"pubTypeList": {"pubType": "Journal Article"}},
        PAPER,
    ]
    with client(
        tmp_path,
        lambda _: httpx.Response(200, json={"resultList": {"result": items}, "hitCount": 3}),
    ) as http:
        records, summary = europe_pmc(
            http, validate_plan({"condition": "asthma"}), [{"branch": "broad", "query": "asthma"}]
        )
    assert len(records) == 1 and summary["status"] == "partial"
    assert len(summary["excluded_records"]) == 2


def test_revalidation_no_store_removes_previous_cache_entry(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                200, json={}, headers={"ETag": "v1", "Cache-Control": "max-age=0"}
            )
        return httpx.Response(304, headers={"Cache-Control": "no-store"})

    with client(tmp_path, handler) as http:
        http.json("crossref", "works/test")
        assert list((tmp_path / "cache").glob("*.json"))
        http.json("crossref", "works/test")
        assert not list((tmp_path / "cache").glob("*.json"))


def test_pubmed_finishing_on_second_page_is_not_reported_as_capped(tmp_path, monkeypatch):
    monkeypatch.setenv("NCBI_CONTACT_EMAIL", "project@example.org")

    def handler(request):
        if request.url.path.endswith("efetch.fcgi"):
            return httpx.Response(200, content=XML)
        ids = ["1", "2", "3", "4", "5"] if request.url.params["retstart"] == "0" else ["6"]
        return httpx.Response(200, json={"esearchresult": {"count": "6", "idlist": ids}})

    with client(tmp_path, handler) as http:
        _, summary = pubmed(
            http,
            validate_plan({"condition": "asthma", "max_pages": 2}),
            [{"branch": "broad", "query": "asthma"}],
        )
    assert len(summary["pages"]) == 2 and not summary["capped"]
