"""Audit a frozen helper arm and export full answers without reviewer material."""

import argparse
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def export(directory, arm):
    protocol = load(directory / "protocol.json")
    assert (
        digest((directory / "protocol.json").read_text())
        == load(directory / "freeze-integrity.json")["protocol_sha256"]
    )
    assert digest((directory / "cases.json").read_text()) == protocol["cases_sha256"]
    for name, expected in protocol["source_files"].items():
        assert digest((directory / "frozen_source" / name).read_text()) == expected, name
    knowledge = load(directory / "knowledge.json")
    cases = load(directory / "cases.json")
    output = directory / arm
    assert load(output / "finished.json")["attempted"] == len(cases)
    assert {p.stem.split(".")[0] for p in output.glob("*.result.json")} == {
        case["id"] for case in cases
    }
    sections = [
        "Synthetic practice run. Repeated development on known questions.\n"
        "Full answers for separate grading; completion is not correctness.\n"
        f"Run: {directory.name}; arm: {arm}; model: {protocol['provider']['model']}\n"
    ]
    observations = []
    for case in cases:
        identity = case["id"]
        payload = {k: v for k, v in case.items() if k != "id"}
        context = {
            "question": case["question"].strip(),
            "source_text": case["source_text"],
            "language": case.get("language", "en"),
            "knowledge_sources": knowledge,
        }
        expected = []
        if arm != "plain":
            expected.append(
                {
                    "role": "system",
                    "content": (directory / f"instructions-{arm}.txt").read_text().strip(),
                }
            )
        expected.append(
            {"role": "user", "content": json.dumps(context, ensure_ascii=False, allow_nan=False)}
        )
        request = load(output / f"{identity}.request.json")
        assert request == expected, identity
        result = load(output / f"{identity}.result.json")
        response = result.get("response", {})
        completed = result["status"] == "completed"
        if completed:
            assert result["comparison_verified"], identity
            assert response["request_sha256"] == digest(
                json.dumps(request, ensure_ascii=False, sort_keys=True)
            ), identity
            for field in ("model", "provider_base_url", "api", "streaming"):
                assert response["provider"][field] == protocol["provider"][field], identity
            if arm != "plain":
                assert result["persistence_verified"], identity
                assert result["request"] == payload | {"version": arm}, identity
            answer = (output / f"{identity}.answer.md").read_text()
            assert answer == response["answer"] + "\n", identity
        else:
            answer = "[NO SUCCESSFUL ANSWER]\n" + str(result.get("error") or response.get("error"))
        sections.append(
            f"\n{'=' * 60}\n{identity}\n\nSOURCE\n{case['source_text']}\n\n"
            f"QUESTION\n{case['question']}\n\nFULL ANSWER\n{answer}\n"
        )
        observations.append({"id": identity, "status": result["status"], "request_verified": True})
    report = {
        "run": directory.name,
        "arm": arm,
        "attempted": len(cases),
        "completed": sum(row["status"] == "completed" for row in observations),
        "correctness_score": None,
        "scope": (
            "Frozen artifacts and saved runner persistence checks; "
            "no fresh database read or grading."
        ),
        "observations": observations,
    }
    for name, content in (
        ("full-answers.txt", "\n".join(sections)),
        ("export-audit.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
    ):
        with (output / name).open("x") as handle:
            handle.write(content)
    print(json.dumps({k: v for k, v in report.items() if k != "observations"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--arm", choices=["v1", "v2", "plain"], default="v2")
    args = parser.parse_args()
    export(args.directory, args.arm)
