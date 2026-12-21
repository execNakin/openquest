import json

import pytest
from genesis_science import controller
from genesis_science.common import GateError


def context(role="planner"):
    names = (
        ["inspect_evidence", "answer"]
        if role == "main"
        else ["spawn_worker", "continue_worker", "inspect_evidence", "finish"]
    )
    names += ["search_literature", "open_paper"]
    return {
        "role": role,
        "tools": [{"name": name} for name in names],
        "evidence": ["plan.json", "qc.json"],
        "last_observation": {"tool_error": "The earlier action failed"},
    }


def action(name="finish", arguments=None):
    return {
        "tool": name,
        "arguments": arguments or {},
        "summary": "Observe the returned evidence before continuing.",
        "plan": [{"task": "Verify computed evidence", "status": "in_progress"}],
        "evidence_ids": ["plan.json"],
    }


@pytest.mark.parametrize(
    "invalid",
    [
        action("shell", {"command": "whoami"}),
        action("finish", {"verified": True}),
        action("inspect_evidence", {"artifact": "../holdout_data.json"}),
        action("spawn_worker", {"kind": "arbitrary", "task": "Read other files"}),
        action("continue_worker", {"worker_id": "worker-1", "message": ""}),
        action("search_literature", {"condition": "asthma", "url": "http://localhost"}),
        action("open_paper", {"record_id": "http://localhost"}),
        action("open_paper", {"record_id": "WORK-" + "a" * 20, "offset": True}),
        action() | {"evidence_ids": ["invented.json"]},
        action() | {"plan": [{"task": "Fake completion", "status": "verified"}]},
    ],
)
def test_adapter_rejects_authority_expansion(invalid):
    with pytest.raises(ValueError):
        controller.validate_decision(invalid, context())


def test_main_agent_cannot_steer_or_run_science():
    for name in ("spawn_worker", "replicate", "finish", "stop"):
        with pytest.raises(ValueError):
            controller.validate_decision(action(name), context("main"))
    controller.validate_decision(action("answer"), context("main"))
    controller.validate_decision(
        action("search_literature", {"condition": "asthma"}), context("main")
    )
    controller.validate_decision(
        action("open_paper", {"record_id": "WORK-" + "a" * 20}), context("main")
    )


@pytest.mark.parametrize("raw", ["unparseable", '{"tool":"replicate"}', "[]"])
def test_malformed_provider_output_returns_feedback_and_real_usage(monkeypatch, raw):
    def respond(messages, **budgets):
        assert json.loads(messages[-1]["content"])["last_observation"]["tool_error"]
        assert budgets == {"chat_tokens": 1800, "response_tokens": 2800}
        return raw, {"llm_used": True, "tokens": 73, "model": "stub-test"}

    monkeypatch.setattr(controller, "request_model", respond)
    result = controller.agent_turn(context())
    assert result["decision"] is None
    assert result["validation_error"]
    assert result["assistant_text"] == raw
    assert result["provider"]["tokens"] == 73


def test_provider_failure_never_selects_an_offline_action(monkeypatch):
    def fail(*args, **kwargs):
        raise GateError("provider_unavailable", "Test provider unavailable")

    monkeypatch.setattr(controller, "request_model", fail)
    with pytest.raises(GateError, match="Test provider unavailable"):
        controller.agent_turn(context())


def test_worker_continuation_preserves_model_action(monkeypatch):
    selected = action(
        "continue_worker",
        {"worker_id": "worker-1", "message": "Inspect the actual error and recover"},
    )
    monkeypatch.setattr(
        controller, "request_model", lambda *a, **k: (json.dumps(selected), {"llm_used": True})
    )
    result = controller.agent_turn(context())
    assert result["decision"] == selected
    assert result["validation_error"] is None


def test_worker_completion_feedback_identifies_misplaced_result(monkeypatch):
    selected = action("worker_done", {"summary": "Admission passed"})
    monkeypatch.setattr(
        controller, "request_model", lambda *a, **k: (json.dumps(selected), {"llm_used": True})
    )
    result = controller.agent_turn(context() | {"tools": [{"name": "worker_done"}]})
    assert result["decision"] is None
    assert result["validation_error"] == (
        "worker_done takes no arguments; provide the response in summary"
    )
