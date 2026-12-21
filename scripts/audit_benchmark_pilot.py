#!/usr/bin/env python3
"""Audit saved pilot inputs, message isolation and source provenance without model calls."""

import argparse
import hashlib
import json
import re
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    manifest = json.loads((directory / "manifest.json").read_text())
    execution = json.loads((directory / "execution-summary.json").read_text())
    checks = []

    def check(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    archive_path = directory / "sealed-inputs.zip"
    check(
        "all_assigned_finished",
        execution["unattempted"] == 0
        and [row["case_id"] for row in execution["cases"]] == manifest["case_order"],
    )
    check("sealed_archive_hash", digest(archive_path.read_bytes()) == manifest["archive_sha256"])
    project = Path(__file__).resolve().parents[1]
    check(
        "frozen_source_inputs_unchanged",
        all(
            (project / path).is_file() and digest((project / path).read_bytes()) == expected
            for path, expected in manifest["input_hashes"].items()
        ),
    )
    with zipfile.ZipFile(archive_path) as archive:
        check("archive_inventory", set(archive.namelist()) == set(manifest["input_hashes"]))
        check(
            "archived_input_hashes",
            all(
                digest(archive.read(path)) == expected
                for path, expected in manifest["input_hashes"].items()
            ),
        )
        reviewer_lines = [
            line
            for path in archive.namelist()
            if "/reviewer/" in path
            for line in archive.read(path).decode().splitlines()
            if len(line.strip()) >= 100
        ]
    cases = []
    returned_models = Counter()
    http_statuses = Counter()
    statuses = Counter()
    errors = Counter()
    all_request_paths = []
    known_tokens = 0
    unknown_usage_calls = 0
    for case_id in manifest["case_order"]:
        folder = directory / case_id
        if not (folder / "result.json").is_file():
            check(f"{case_id}_attempted", False)
            continue
        result = json.loads((folder / "result.json").read_text())
        statuses[result["execution_status"]] += 1
        check(
            f"{case_id}_one_finished_attempt", result["attempt"] == 1 and result.get("finished_at")
        )
        check(
            f"{case_id}_input_hash",
            digest((folder / "input.md").read_bytes()) == result["input_hash"],
        )
        calls = sorted(folder.glob("call-*.request.json"))
        all_request_paths.extend(calls)
        check(f"{case_id}_reserved_calls_accounted", len(calls) == len(result["calls"]))
        check(f"{case_id}_call_ceiling", 1 <= len(calls) <= (8 if case_id[0] == "C" else 1))
        for index, path in enumerate(calls):
            request = json.loads(path.read_text())
            settings = manifest["settings"]
            chat = settings["api"] == "chat_completions"
            messages = request["messages" if chat else "input"]
            if index == 0:
                initial = json.dumps(
                    messages[:2], ensure_ascii=False, sort_keys=True, allow_nan=False
                ).encode()
                check(f"{case_id}_initial_prompt_hash", digest(initial) == result["prompt_hash"])
            check(
                f"{case_id}_{index + 1}_isolated_input",
                messages[0]["role"] == "system"
                and messages[1] == {"role": "user", "content": (folder / "input.md").read_text()}
                and not any(
                    key in request for key in ("conversation", "previous_response_id", "tools")
                )
                and ("store" not in request if chat else request.get("store") is False),
            )
            check(
                f"{case_id}_{index + 1}_provider_settings",
                request["model"] == manifest["settings"]["model"]
                and request["stream"] is True
                and request["max_tokens" if chat else "max_output_tokens"]
                == settings["max_output_tokens"]
                and (
                    request["temperature"] == settings["temperature"]
                    and request["top_p"] == settings["top_p"]
                    and request["chat_template_kwargs"]["enable_thinking"]
                    == settings["enable_thinking"]
                    and request["response_format"] == {"type": "json_object"}
                    if chat
                    else request["reasoning"]["effort"] == settings["reasoning_effort"]
                ),
            )
            # This exact-text audit supplements message construction; it does not prove
            # backend memory policy or exclude semantic contamination/pretraining.
            candidate_context = "\n".join(
                item["content"] for item in messages if item["role"] in ("system", "user")
            )
            check(
                f"{case_id}_{index + 1}_no_reviewer_text",
                not any(line in candidate_context for line in reviewer_lines),
            )
            metadata = result["calls"][index]
            check(
                f"{case_id}_{index + 1}_metadata_matches",
                json.loads(
                    path.with_name(path.name.replace(".request.json", ".meta.json")).read_text()
                )
                == metadata,
            )
            usage = metadata.get("usage", {}).get("total_tokens")
            if usage is None:
                unknown_usage_calls += 1
            else:
                known_tokens += usage
            returned_models[str(metadata.get("returned_model"))] += 1
            if metadata.get("status") == "error":
                errors[str(metadata.get("error_code"))] += 1
            if metadata.get("status") == "ok":
                events = path.with_name(path.name.replace(".request.json", ".sse")).read_text()
                check(
                    f"{case_id}_{index + 1}_terminal_stream_event",
                    bool(re.search(r'"finish_reason"\s*:\s*"stop"', events))
                    if chat
                    else '"response.completed"' in events,
                )
                response = json.loads(
                    path.with_name(path.name.replace(".request.json", ".response.json")).read_text()
                )
                check(
                    f"{case_id}_{index + 1}_saved_response_matches",
                    response.get("usage") == metadata.get("usage")
                    and response.get("model") == metadata.get("returned_model")
                    and response["choices"][0]["message"]["content"]
                    == path.with_name(path.name.replace(".request.json", ".txt")).read_text(),
                )
        source_ids = set()
        for tool in result.get("tools", []):
            observation = tool["observation"]
            if tool["tool"] == "search":
                source_ids.update(row["record_id"] for row in observation.get("records", []))
            elif tool["tool"] == "open":
                check(
                    f"{case_id}_open_only_observed_id",
                    tool["arguments"]["record_id"] in source_ids,
                )
        for item in result.get("retrieval_request_log", []):
            http_statuses[f"{item['provider']}:{item['http_status']}:{item['error_code']}"] += 1
        check(
            f"{case_id}_retrieval_budget",
            len(result.get("retrieval_request_log", []))
            <= (manifest["settings"]["paper_http_budget"] if case_id[0] == "C" else 0),
        )
        answer_path = folder / "answer.md"
        check(
            f"{case_id}_answer_status",
            (answer_path.is_file() and bool(answer_path.read_text().strip()))
            == (result["execution_status"] == "completed"),
        )
        cases.append(
            {
                "case_id": case_id,
                "execution_status": result["execution_status"],
                "model_requests": len(calls),
                "elapsed_ms": result["elapsed_ms"],
                "answer_sha256": digest(answer_path.read_bytes()) if answer_path.exists() else None,
                "mentioned_dois": sorted(
                    set(re.findall(r"10\.\d{4,9}/[^\s)\]<>\"|]+", answer_path.read_text()))
                )
                if answer_path.exists()
                else [],
                "failed_stream_bytes": {
                    path.name: path.stat().st_size
                    for path in folder.glob("call-*.sse")
                    if json.loads(path.with_suffix(".meta.json").read_text()).get("status")
                    == "error"
                },
            }
        )
    check("request_count_matches", len(all_request_paths) == execution["model_requests"])
    check("completion_count_matches", statuses["completed"] == execution["completed"])
    check("reported_tokens_match", known_tokens == execution["known_total_tokens"])
    check("unknown_usage_count_matches", unknown_usage_calls == execution["unknown_usage_calls"])
    inventory = {
        str(path.relative_to(directory)): digest(path.read_bytes())
        for path in directory.rglob("*")
        if path.is_file() and path.name != "integrity-audit.json" and ".tmp" not in path.name
    }
    report = {
        "at": datetime.now(UTC).isoformat(),
        "directory": str(directory),
        "passed": all(item["passed"] for item in checks),
        "assigned": len(manifest["case_order"]),
        "execution_statuses": dict(statuses),
        "returned_models": dict(returned_models),
        "provider_errors": dict(errors),
        "retrieval_http_statuses": dict(http_statuses),
        "checks": checks,
        "cases": cases,
        "file_sha256": inventory,
        "limitations": [
            "Saved-request and byte-integrity audit, not proof of an OS sandbox or backend memory.",
            "Citation validity and scientific correctness require separate review "
            "of saved answers.",
            "Local hashes are not a digital signature against the workspace owner.",
        ],
    }
    (directory / "integrity-audit.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False)
    )
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "passed",
                    "assigned",
                    "execution_statuses",
                    "returned_models",
                    "provider_errors",
                    "retrieval_http_statuses",
                )
            },
            indent=2,
        )
    )
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
