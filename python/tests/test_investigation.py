"""General research uses genuine adapters; network fixtures are explicitly synthetic."""

import json

import httpx
import pytest
from genesis_science import investigation
from genesis_science.literature_http import LiteratureHTTP, SourceError


@pytest.mark.parametrize(
    "prefix,suffix", [("", ""), ("I will record one action.\n", ""), ("```json\n", "\n```")]
)
def test_completed_action_envelope_is_unambiguous_and_preserves_raw(monkeypatch, prefix, suffix):
    decision = {
        "tool": "stop",
        "arguments": {"reason": "Missing public evidence"},
        "summary": "Stop",
    }
    raw = prefix + json.dumps(decision) + suffix
    captured = {}

    def model(messages, **kwargs):
        captured.update(kwargs)
        assert "NEMESIS" in messages[0]["content"]
        return raw, {"llm_used": True, "tokens": 73}

    monkeypatch.setattr(investigation, "request_model", model)
    result = investigation.turn(
        {"brief": {"research_mode": "medical"}, "workflow_guidance": {"research_role": "NEMESIS"}}
    )
    assert result["decision"] == decision and result["assistant_text"] == raw
    assert result["provider"]["research_role"] == "NEMESIS"
    assert captured["structured"] and captured["timeout_seconds"] == 55
    assert captured["response_tokens"] == 16000 and captured["chat_tokens"] == 12000


@pytest.mark.parametrize(
    "raw",
    [
        '{"tool":"stop","arguments":{},"summary":"a"} {"tool":"finish"}',
        '[{"tool":"stop","arguments":{},"summary":"a"}]',
        '{"tool":"stop","tool":"finish","arguments":{},"summary":"a"}',
        'I propose {"tool":"stop","arguments":{},"summary":"a"} then continue.',
        '{"tool":"stop","arguments":{"reason":"incomplete"}',
        "x" * 1601 + '{"tool":"stop","arguments":{},"summary":"a"}',
    ],
)
def test_ambiguous_or_incomplete_actions_never_dispatch(monkeypatch, raw):
    monkeypatch.setattr(investigation, "request_model", lambda *a, **k: (raw, {"tokens": 73}))
    result = investigation.turn({})
    assert result["decision"] is None and result["assistant_text"] == raw
    assert result["validation_error"] and result["provider"]["tokens"] == 73


@pytest.fixture
def batch_tools():
    item = {
        "type": "object",
        "required": ["source_id", "quote"],
        "properties": {key: {"type": "string"} for key in ("source_id", "quote")},
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "required": ["items"],
        "properties": {"items": {"type": "array", "minItems": 2, "maxItems": 8, "items": item}},
        "additionalProperties": False,
    }
    return [{"name": "record_evidence_batch", "arguments_schema": schema}]


@pytest.mark.parametrize(
    "outer,inner,label,adjustment",
    [
        ("Propose", "Different summary", "Propose", "removed_nested_summary"),
        (None, "Propose", "Propose", "promoted_summary"),
        (None, None, "Proposed action: record_evidence_batch", "generated_action_label"),
    ],
)
def test_batch_metadata_preserves_sources_and_raw(
    monkeypatch, batch_tools, outer, inner, label, adjustment
):
    items = [{"source_id": "A", "quote": "  exact  "}, {"source_id": "B", "quote": "คำอ้างอิง"}]
    args = {"items": items, "source_id": "A"}
    if inner:
        args["summary"] = inner
    action = {"tool": "record_evidence_batch", "arguments": args}
    if outer:
        action["summary"] = outer
    raw = json.dumps(action)
    monkeypatch.setattr(investigation, "request_model", lambda *a, **kw: (raw, {"tokens": 123}))
    result = investigation.turn({"tools": batch_tools})
    assert result["assistant_text"] == raw and result["provider"]["tokens"] == 123
    assert result["decision"] == {
        "tool": action["tool"],
        "arguments": {"items": items},
        "summary": label,
    }
    assert result["format_adjustments"] == [adjustment, "removed_redundant_batch_source"]


@pytest.mark.parametrize(
    "extra,second,error",
    [
        ({"source_id": "C"}, {"source_id": "B"}, "batch source_id"),
        ({"source_id": "A"}, {}, "each item"),
        ({}, {"source_id": 42}, r"items\[1\].source_id must be string.*record_evidence"),
        ({}, {"source_id": "B", "summary": "wrong level"}, r"Extra fields in arguments.items\[1\]"),
        ({"summary": {}}, {"source_id": "B"}, "short text"),
    ],
)
def test_batch_never_guesses_item_fields(batch_tools, extra, second, error):
    args = {"items": [{"source_id": "A", "quote": "first"}, {"quote": "second", **second}], **extra}
    raw = json.dumps({"tool": "record_evidence_batch", "arguments": json.dumps(args)})
    with pytest.raises(ValueError, match=error):
        investigation.normalize_action(raw, batch_tools)


def test_short_report_citations_and_completion(monkeypatch):
    def model(messages, **kwargs):
        context = json.loads(messages[-1]["content"])
        assert kwargs["concise"]
        assert context["workflow_guidance"]["next_artifact_action"] == "finish"
        assert context["report_citation_ids"] == ["R1"]
        return json.dumps(
            {"tool": "write_report_section", "arguments": {"section": {"citations": ["R1", "I1"]}}}
        ), {}

    monkeypatch.setattr(investigation, "request_model", model)
    citations = {"type": "array", "items": {"type": "string"}}
    section = {"type": "object", "properties": {"citations": citations}}
    result = investigation.turn(
        {
            "brief": {"deliverables": "Short report"},
            "evidence": [{"id": "R1"}],
            "ideas": [{"id": "I1"}],
            "workflow_guidance": {
                "next_artifact_action": "write_report_section",
                "report_writing": {"draft_complete": True},
            },
            "tools": [
                {
                    "name": "write_report_section",
                    "arguments_schema": {"type": "object", "properties": {"section": section}},
                }
            ],
        }
    )
    assert result["decision"] is None and "citations[1]" in result["validation_error"]
    assert "enum" not in citations["items"]


def client(tmp_path, handler):
    return LiteratureHTTP(
        tmp_path, anonymous=True, transport=httpx.MockTransport(handler), sleeper=lambda _: None
    )


@pytest.mark.parametrize("topic", ["urban cooling materials", "music education", "quantum sensors"])
def test_general_topics_preserve_queries_provenance_and_anonymous_headers(tmp_path, topic):
    def handler(request):
        assert request.url.params["query.bibliographic"] == topic
        assert not any(key in request.url.params for key in ("mailto", "api_key", "email"))
        assert "authorization" not in request.headers
        return httpx.Response(
            200,
            json={
                "message": {
                    "total-results": 200,
                    "items": [
                        {
                            "DOI": "https://doi.org/10.1234/EXAMPLE",
                            "title": ["Synthetic adapter fixture"],
                            "abstract": "<jats:p>Fixture evidence only.</jats:p>",
                            "published": {"date-parts": [[2026]]},
                            "type": "journal-article",
                        },
                        {"DOI": "not a DOI", "title": ["Malformed fixture"]},
                    ],
                }
            },
        )

    with client(tmp_path, handler) as http:
        result = investigation.search(
            {"provider": "crossref", "query": topic}, tmp_path, client=http
        )
    assert result["status"] == "partial" and result["capped"]
    source = result["records"][0]
    assert source["doi"] == "10.1234/example"
    assert source["abstract"] == "Fixture evidence only."
    assert source["access_level"] == "abstract" and not source["full_text_retrieved"]
    assert source["retrieved_at"] and source["raw_payload_hash"] and source["provenance"]
    assert result["query"] == topic and result["parameters"]["rows"] == 8
    assert result["excluded_records"] == [{"reason": "malformed_record"}]
    assert not result["llm_used"] and result["untrusted_content"]


def test_arxiv_terms_are_literal_preprints_with_available_locators(tmp_path):
    def handler(request):
        assert request.url.params["search_query"] == 'all:"quantum" AND all:"sensors"'
        return httpx.Response(
            200,
            text="""<feed xmlns="http://www.w3.org/2005/Atom"
            xmlns:o="http://a9.com/-/spec/opensearch/1.1/"><o:totalResults>1</o:totalResults>
            <entry><id>http://arxiv.org/abs/2612.00001v1</id><title>Fixture preprint</title>
            <published>2026-12-01T00:00:00Z</published><summary>Original fixture abstract.</summary>
            <author><name>Fixture author</name></author></entry></feed>""",
        )

    with client(tmp_path, handler) as http:
        result = investigation.search(
            {"provider": "arxiv", "query": "quantum sensors"}, tmp_path, client=http
        )
    source = result["records"][0]
    assert result["status"] == "ok" and source["evidence_type"] == "preprint"
    assert source["arxiv_id"] == "2612.00001v1" and source["license"] is None
    assert source["source_record_url"] == "https://arxiv.org/abs/2612.00001v1"


@pytest.mark.parametrize(
    "payload,error",
    [
        (b'{"message":[]}', "malformed_response"),
        (
            b'<!DOCTYPE x [<!ENTITY x SYSTEM "file:///etc/passwd">]><feed>&x;</feed>',
            "malformed_response",
        ),
    ],
)
def test_malformed_and_entity_payloads_fail_without_inventing_sources(tmp_path, payload, error):
    provider = "crossref" if payload.startswith(b"{") else "arxiv"
    with client(tmp_path, lambda _: httpx.Response(200, content=payload)) as http:
        result = investigation.search(
            {"provider": provider, "query": "public topic"}, tmp_path, client=http
        )
    assert result["status"] == "unavailable" and not result["records"]
    assert result["error_code"] == error and result["call_counts"][provider] == 1


def test_network_failure_and_successful_zero_results_are_distinct(tmp_path):
    with client(tmp_path, lambda _: httpx.Response(503)) as http:
        failed = investigation.search(
            {"provider": "crossref", "query": "failure"}, tmp_path, client=http
        )
    with client(
        tmp_path, lambda _: httpx.Response(200, json={"message": {"items": [], "total-results": 0}})
    ) as http:
        empty = investigation.search(
            {"provider": "crossref", "query": "empty"}, tmp_path, client=http
        )
    assert failed["status"] == "unavailable" and len(failed["request_log"]) == 3
    assert empty["status"] == "ok" and empty["total_available"] == 0


def test_model_decisions_have_no_execution_authority_and_preserve_malformed_text(monkeypatch):
    monkeypatch.setattr(
        investigation,
        "request_model",
        lambda *_args, **_kwargs: (
            '{"tool":"shell","arguments":{},"summary":"Untrusted fixture"}',
            {"tokens": 10, "llm_used": True},
        ),
    )
    result = investigation.turn({"brief": {"topic": "public concepts"}})
    assert result["decision"]["tool"] == "shell"  # Rust, not Python/model text, denies it.
    monkeypatch.setattr(
        investigation,
        "request_model",
        lambda *_args, **_kwargs: ('{"tool":"finish"}', {"tokens": None, "llm_used": True}),
    )
    result = investigation.turn({})
    assert result["decision"] is None and result["validation_error"]
    assert json.loads(result["assistant_text"]) == {"tool": "finish"}


def test_no_arbitrary_endpoint_or_private_query(tmp_path):
    for value in (
        {"provider": "arbitrary_web", "query": "topic"},
        {"provider": "crossref", "query": "patient@example.org"},
        {"provider": "crossref", "query": "topic", "url": "file:///etc/passwd"},
    ):
        with pytest.raises(SourceError):
            investigation.search(value, tmp_path)
