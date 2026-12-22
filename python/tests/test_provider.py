import io
import json
import time
from urllib.error import HTTPError, URLError

import pytest
from genesis_science import agents
from genesis_science.common import GateError


def configure(monkeypatch):
    monkeypatch.setenv("GENESIS_LLM_BASE_URL", "https://agentrouter.org/v1")
    monkeypatch.setenv("GENESIS_LLM_MODEL", "deepseek-v4.1-flash")
    monkeypatch.setenv("GENESIS_LLM_API_KEY", "test-only-secret")
    monkeypatch.setenv("GENESIS_LLM_STREAM", "false")
    monkeypatch.setenv("GENESIS_LLM_API", "chat_completions")


@pytest.mark.parametrize("helper_mode", [False, True])
def test_nemotron_stream_excludes_reasoning_and_reads_usage(monkeypatch, helper_mode):
    configure(monkeypatch)
    monkeypatch.setenv("GENESIS_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("GENESIS_LLM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    monkeypatch.setenv("GENESIS_LLM_STREAM", "true")

    def respond(request, timeout):
        assert request.full_url == "https://integrate.api.nvidia.com/v1/chat/completions"
        body = json.loads(request.data)
        assert body["stream"]
        assert body["chat_template_kwargs"]["enable_thinking"] is (not helper_mode)
        assert (body["temperature"], body["top_p"], body["max_tokens"]) == (
            0.1 if helper_mode else 1,
            0.95,
            16384,
        )
        return io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning_content":"private","content":null}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n'
            b'data: {"choices":[],"usage":{"total_tokens":22}}\n\ndata: [DONE]\n\n'
        )

    monkeypatch.setattr(agents, "urlopen", respond)
    if helper_mode:
        from genesis_science.helper import REQUEST_LIMITS

        limits = REQUEST_LIMITS
    else:
        limits = {}
    text, meta = agents.request_model([{"role": "user", "content": "Reply OK"}], **limits)
    assert text == "OK" and meta["tokens"] == 22 and "private" not in json.dumps(meta)


def test_nvidia_key_only_env_uses_default_provider(monkeypatch):
    for name in (
        "GENESIS_LLM_BASE_URL",
        "GENESIS_LLM_MODEL",
        "GENESIS_LLM_API_KEY",
        "GENESIS_LLM_API",
        "GENESIS_LLM_STREAM",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only-secret")

    def respond(request, timeout):
        assert request.full_url == "https://integrate.api.nvidia.com/v1/chat/completions"
        assert request.get_header("Authorization") == "Bearer test-only-secret"
        body = json.loads(request.data)
        assert body["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
        assert body["stream"] is True
        return io.BytesIO(
            b'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n'
            b'data: {"choices":[],"usage":{"total_tokens":3}}\n\n'
            b"data: [DONE]\n\n"
        )

    monkeypatch.setattr(agents, "urlopen", respond)
    text, metadata = agents.request_model([{"role": "user", "content": "Reply OK"}])
    assert text == "OK" and metadata["tokens"] == 3


def test_nvidia_structured_investigation_omits_undocumented_response_format(monkeypatch):
    for name in (
        "GENESIS_LLM_BASE_URL",
        "GENESIS_LLM_MODEL",
        "GENESIS_LLM_API_KEY",
        "GENESIS_LLM_API",
        "GENESIS_LLM_STREAM",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only-secret")

    def respond(request, timeout):
        assert request.full_url == "https://integrate.api.nvidia.com/v1/chat/completions"
        assert timeout == 55
        body = json.loads(request.data)
        assert "response_format" not in body
        assert body["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
        assert body["chat_template_kwargs"] == {"enable_thinking": True}
        assert (body["temperature"], body["top_p"], body["max_tokens"], body["stream"]) == (
            1.0,
            0.95,
            16384,
            True,
        )
        chunk = {
            "choices": [
                {"delta": {"content": json.dumps({"tool": "stop"})}, "finish_reason": "stop"}
            ]
        }
        return io.BytesIO(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode())

    monkeypatch.setattr(agents, "urlopen", respond)
    text, metadata = agents.request_model(
        [
            {"role": "system", "content": "Return one JSON action."},
            {"role": "user", "content": '{"agent":"Planner","tools":[]}'},
        ],
        chat_tokens=12000,
        response_tokens=16000,
        timeout_seconds=55,
        structured=True,
    )
    assert json.loads(text) == {"tool": "stop"}
    assert metadata["llm_used"] and metadata["streaming"]


def test_live_access_denial_is_sanitized_and_never_becomes_offline(monkeypatch):
    configure(monkeypatch)

    def denied(request, timeout):
        assert request.get_header("Authorization") == "Bearer test-only-secret"
        assert request.full_url == "https://agentrouter.org/v1/chat/completions"
        assert timeout == 40
        raise HTTPError(request.full_url, 401, "unauthorized", {}, io.BytesIO(b"test-only-secret"))

    monkeypatch.setattr(agents, "urlopen", denied)
    with pytest.raises(GateError) as error:
        agents.model_advice("HYPOTHESIS", {"PLAN": {}}, "live")
    assert error.value.code == "provider_access_denied"
    assert "401" in str(error.value) and "test-only-secret" not in str(error.value)


def test_provider_request_rejection_is_sanitized_and_actionable(monkeypatch):
    configure(monkeypatch)

    def rejected(request, timeout):
        raise HTTPError(
            request.full_url,
            400,
            "invalid request",
            {},
            io.BytesIO(b"test-only-secret and echoed prompt"),
        )

    monkeypatch.setattr(agents, "urlopen", rejected)
    with pytest.raises(GateError) as error:
        agents.request_model([{"role": "user", "content": "Public synthetic topic"}])
    assert error.value.code == "provider_request_rejected"
    assert "400" in str(error.value) and "compatibility" in str(error.value)
    assert "test-only-secret" not in str(error.value)
    assert "echoed prompt" not in str(error.value)


@pytest.mark.parametrize("failure", ["http", "network"])
def test_provider_outage_propagates_once_without_response_content_or_offline_switch(
    monkeypatch, failure
):
    configure(monkeypatch)
    calls = []

    def unavailable(request, timeout):
        calls.append(request.full_url)
        if failure == "http":
            raise HTTPError(
                request.full_url, 503, "test-only-secret", {}, io.BytesIO(b"test-only-secret")
            )
        raise URLError("test-only-secret")

    monkeypatch.setattr(agents, "urlopen", unavailable)
    with pytest.raises(GateError) as error:
        agents.request_model([{"role": "user", "content": "Public research topic"}])
    assert len(calls) == 1
    assert error.value.code == (
        "provider_http_error" if failure == "http" else "provider_unavailable"
    )
    assert "test-only-secret" not in str(error.value)
    assert "No offline fallback was used" in str(error.value)
    assert "experiment in Offline mode" not in str(error.value)


def test_live_response_keeps_provider_model_and_usage_without_key(monkeypatch):
    configure(monkeypatch)

    def respond(request, timeout):
        body = json.loads(request.data)
        assert body["model"] == "deepseek-v4.1-flash" and body["max_tokens"] == 900
        assert "test-only-secret" not in request.data.decode()
        answer = {
            "summary": "Check independent cohorts.",
            "evidence_ids": ["PLAN"],
            "limitations": [],
        }
        return io.BytesIO(
            json.dumps(
                {
                    "model": "deepseek-v4.1-flash",
                    "choices": [{"message": {"content": json.dumps(answer)}}],
                    "usage": {"total_tokens": 37},
                }
            ).encode()
        )

    monkeypatch.setattr(agents, "urlopen", respond)
    result = agents.model_advice("HYPOTHESIS", {"PLAN": {}}, "live")
    assert result["llm_used"] and result["tokens"] == 37
    assert result["response_model"] == "deepseek-v4.1-flash"
    assert "test-only-secret" not in json.dumps(result)


def test_local_stream_assembles_chunks_and_usage_without_authorization(monkeypatch):
    monkeypatch.setenv("GENESIS_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    monkeypatch.setenv("GENESIS_LLM_MODEL", "gpt-6.1-sol")
    monkeypatch.setenv("GENESIS_LLM_STREAM", "true")
    monkeypatch.delenv("GENESIS_LLM_API_KEY", raising=False)
    answer = json.dumps(
        {
            "summary": "Review the frozen plan.",
            "evidence_ids": ["PLAN"],
            "limitations": ["Synthetic evidence only"],
        }
    )

    def respond(request, timeout):
        assert request.get_header("Authorization") is None
        assert json.loads(request.data)["stream"] is True
        events = [
            {"model": "gpt-6.1-sol", "choices": [{"delta": {"content": part}}]}
            for part in (answer[:17], answer[17:])
        ]
        events.append(
            {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"total_tokens": 42}}
        )
        return io.BytesIO(
            b'data: {"type":"response.in_progress","response":{"id":"truncated\n\n'
            + (
                "".join("data: " + json.dumps(e) + "\n\n" for e in events) + "data: [DONE]\n\n"
            ).encode()
        )

    monkeypatch.setattr(agents, "urlopen", respond)
    result = agents.model_advice("HYPOTHESIS", {"PLAN": {}}, "live")
    assert result["llm_used"] and result["streaming"] and result["tokens"] == 42
    assert result["response_model"] == "gpt-6.1-sol"
    assert result["skipped_non_chat_events"] == 1


def test_truncated_response_events_are_ignored_but_chat_errors_are_rejected():
    import time

    lines = b'data: {"type":"response.output_item.added","item":{"type":"reasoning"\n\n'
    lines += b'data: {"type":"response.output_te\n\n'
    lines += b'data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"stop"}]}\n\n'
    result = agents.read_model_response(io.BytesIO(lines), True, time.perf_counter())
    assert result["choices"][0]["message"]["content"] == "{}"
    assert result["skipped_non_chat_events"] == 2
    with pytest.raises(ValueError):
        agents.read_model_response(
            io.BytesIO(b'data: {"choices": broken}\n'), True, time.perf_counter()
        )


@pytest.mark.parametrize(
    "tail", [b"", b"data: [DONE]\n\n", b'data: {"choices":[{"finish_reason":"length"}]}\n\n']
)
def test_incomplete_stream_cannot_be_released(monkeypatch, tail):
    configure(monkeypatch)
    monkeypatch.setenv("GENESIS_LLM_STREAM", "true")
    monkeypatch.setattr(
        agents,
        "urlopen",
        lambda *a, **k: io.BytesIO(b'data: {"choices":[{"delta":{"content":"{}"}}]}\n\n' + tail),
    )
    with pytest.raises(GateError, match="LLM"):
        agents.model_advice("NEMESIS", {"PLAN": {}}, "live")


def response_payload(answer):
    return {
        "status": "completed",
        "model": "gpt-6.1-sol",
        "usage": {"total_tokens": 73},
        "output": [
            {"type": "reasoning", "summary": [{"text": "Not advisory output"}]},
            {
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [{"type": "output_text", "text": answer}],
            },
        ],
    }


@pytest.mark.parametrize("streaming", [True, False])
def test_responses_transport_requires_completed_advice_and_records_usage(monkeypatch, streaming):
    configure(monkeypatch)
    monkeypatch.setenv("GENESIS_LLM_API", "responses")
    monkeypatch.setenv("GENESIS_LLM_STREAM", str(streaming).lower())
    monkeypatch.setenv("GENESIS_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    monkeypatch.delenv("GENESIS_LLM_API_KEY")
    answer = json.dumps(
        {"summary": "Review uncertainty.", "evidence_ids": ["PLAN"], "limitations": []}
    )

    def respond(request, timeout):
        assert request.full_url == "http://127.0.0.1:8000/v1/responses"
        body = json.loads(request.data)
        assert "input" in body and body["max_output_tokens"] == 1600
        assert "messages" not in body and "temperature" not in body
        assert request.get_header("Authorization") is None
        completed = response_payload(answer)
        if not streaming:
            return io.BytesIO(json.dumps(completed).encode())
        events = [
            {"type": "response.output_text.delta", "delta": answer[:13]},
            {"type": "response.reasoning_summary_text.delta", "delta": "Not advisory output"},
            {"type": "response.output_text.delta", "delta": answer[13:]},
            {"type": "response.completed", "response": completed},
        ]
        return io.BytesIO("".join("data: " + json.dumps(e) + "\n\n" for e in events).encode())

    monkeypatch.setattr(agents, "urlopen", respond)
    result = agents.model_advice("NEMESIS", {"PLAN": {}}, "live")
    assert result["summary"] == "Review uncertainty."
    assert result["llm_used"] and result["tokens"] == 73
    assert result["response_model"] == "gpt-6.1-sol" and result["api"] == "responses"
    assert result["endpoint"].endswith("/responses")


def test_longer_bounded_call_releases_only_completed_matching_response(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("GENESIS_LLM_API", "responses")
    monkeypatch.setenv("GENESIS_LLM_STREAM", "true")
    events = [
        {"type": "response.output_text.delta", "delta": "{}"},
        {"type": "response.completed", "response": response_payload("{}")},
    ]
    raw = "".join("data: " + json.dumps(e) + "\n\n" for e in events).encode()
    clock = iter([0, 42, 48, 48])
    monkeypatch.setattr(agents.time, "perf_counter", lambda: next(clock, 48))

    def respond(request, timeout):
        assert timeout == 55
        return io.BytesIO(raw)

    monkeypatch.setattr(agents, "urlopen", respond)
    answer, metadata = agents.request_model([], timeout_seconds=55)
    assert answer == "{}" and metadata["tokens"] == 73
    assert metadata["duration_ms"] == 48000
    monkeypatch.setattr(agents.time, "perf_counter", lambda: 56)
    with pytest.raises(GateError) as error:
        agents.read_responses_response(io.BytesIO(raw), True, 0, timeout_seconds=55)
    assert error.value.code == "provider_response_limit"
    with pytest.raises(GateError) as error:
        agents.request_model([], timeout_seconds=56)
    assert error.value.code == "invalid_provider_timeout"


@pytest.mark.parametrize("kind", ["response.failed", "response.incomplete", "error"])
def test_responses_stream_rejects_explicit_errors(kind):
    stream = io.BytesIO(("data: " + json.dumps({"type": kind}) + "\n\n").encode())
    with pytest.raises(GateError) as error:
        agents.read_responses_response(stream, True, time.perf_counter())
    assert error.value.code == "provider_stream_error"


def test_responses_stream_never_infers_completion_from_text_or_done():
    raw = b'data: {"type":"response.output_text.delta","delta":"{}"}\n\ndata: [DONE]\n\n'
    with pytest.raises(GateError) as error:
        agents.read_responses_response(io.BytesIO(raw), True, time.perf_counter())
    assert error.value.code == "provider_incomplete"


def test_responses_stream_rejects_mismatched_deltas_and_terminal_output():
    events = [
        {"type": "response.output_text.delta", "delta": "lost text"},
        {"type": "response.completed", "response": response_payload("{}")},
    ]
    raw = "".join("data: " + json.dumps(e) + "\n\n" for e in events).encode()
    with pytest.raises(GateError) as error:
        agents.read_responses_response(io.BytesIO(raw), True, time.perf_counter())
    assert error.value.code == "provider_stream_error"


@pytest.mark.parametrize("status", ["in_progress", "incomplete", "failed"])
def test_responses_terminal_status_must_be_complete(status):
    payload = response_payload("{}") | {"status": status}
    with pytest.raises(GateError) as error:
        agents.completed_response(payload)
    assert error.value.code == "provider_incomplete"


def test_native_sse_multiline_crlf_comment_and_unterminated_completion():
    event = json.dumps({"type": "response.completed", "response": response_payload("{}")}, indent=2)
    framed = b": heartbeat\r\nevent: response.completed\r\n"
    framed += "".join("data: " + line + "\r\n" for line in event.splitlines()).encode()
    result = agents.read_responses_response(io.BytesIO(framed + b"\r\n"), True, time.perf_counter())
    assert result["choices"][0]["message"]["content"] == "{}"
    with pytest.raises(GateError) as error:
        agents.read_responses_response(io.BytesIO(framed), True, time.perf_counter())
    assert error.value.code == "provider_incomplete"


@pytest.mark.parametrize("api", ["responses", "chat_completions"])
def test_structured_request_and_sanitized_malformed_transport_diagnostic(monkeypatch, api):
    configure(monkeypatch)
    monkeypatch.setenv("GENESIS_LLM_API", api)

    def respond(request, timeout):
        body = json.loads(request.data)
        if api == "responses":
            assert body["text"] == {"format": {"type": "json_object"}}
            assert body["reasoning"] == {"effort": "low"}
        else:
            assert body["response_format"] == {"type": "json_object"}
        return io.BytesIO(b'{"test-only-secret": invalid json}')

    monkeypatch.setattr(agents, "urlopen", respond)
    with pytest.raises(GateError) as error:
        agents.request_model([], structured=True)
    assert error.value.code == "invalid_provider_json"
    assert "column" in str(error.value) and "test-only-secret" not in str(error.value)


@pytest.mark.parametrize("api", ["responses", "chat_completions"])
@pytest.mark.parametrize(
    "code", ["provider_response_limit", "provider_stream_error", "provider_incomplete"]
)
def test_transport_gate_diagnostics_survive_request_boundary(monkeypatch, api, code):
    configure(monkeypatch)
    monkeypatch.setenv("GENESIS_LLM_API", api)
    monkeypatch.setattr(agents, "urlopen", lambda *a, **k: io.BytesIO())

    def rejected(*args, **kwargs):
        raise GateError(code, "Bounded provider diagnostic; no response content")

    reader = "read_responses_response" if api == "responses" else "read_model_response"
    monkeypatch.setattr(agents, reader, rejected)
    with pytest.raises(GateError) as error:
        agents.request_model([])
    assert error.value.code == code


@pytest.mark.parametrize("api", ["responses", "chat_completions"])
def test_stream_protocol_overhead_has_separate_bounded_budget(api):
    answer = "ก" * 3000
    if api == "responses":
        delta = {"type": "response.output_text.delta", "delta": "ก", "item_id": "x" * 180}
        terminal = {"type": "response.completed", "response": response_payload(answer)}
        reader = agents.read_responses_response
    else:
        delta = {"id": "x" * 180, "choices": [{"delta": {"content": "ก"}}]}
        terminal = {"choices": [{"delta": {}, "finish_reason": "stop"}]}
        reader = agents.read_model_response
    raw = ("data: " + json.dumps(delta) + "\n\n").encode() * 3000
    raw += ("data: " + json.dumps(terminal) + "\n\n").encode()
    assert agents.RESPONSE_BYTES < len(raw) < agents.STREAM_BYTES
    result = reader(io.BytesIO(raw), True, time.perf_counter())
    assert result["choices"][0]["message"]["content"] == answer
    with pytest.raises(GateError) as error:
        reader(
            io.BytesIO(raw[: -len(("data: " + json.dumps(terminal) + "\n\n").encode())]),
            True,
            time.perf_counter(),
        )
    assert error.value.code == "provider_incomplete"


@pytest.mark.parametrize("api", ["responses", "chat_completions"])
def test_stream_wire_and_decoded_text_limits_remain_enforced(api):
    reader = agents.read_responses_response if api == "responses" else agents.read_model_response
    for raw in (
        b":" + b"x" * agents.STREAM_BYTES + b"\n\n",
        (
            "data: "
            + json.dumps(
                {"type": "response.output_text.delta", "delta": "ก" * 180000}
                if api == "responses"
                else {"choices": [{"delta": {"content": "ก" * 180000}}]}
            )
            + "\n\n"
        ).encode(),
    ):
        with pytest.raises(GateError) as error:
            reader(io.BytesIO(raw), True, time.perf_counter())
        assert error.value.code == "provider_response_limit"
    with pytest.raises(GateError) as error:
        agents.completed_response(response_payload("ก" * 180000))
    assert error.value.code == "provider_response_limit"
