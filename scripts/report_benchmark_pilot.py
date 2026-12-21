#!/usr/bin/env python3
"""Combine saved execution and explicit reviewer marks; never infer a semantic score."""

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    execution = json.loads((directory / "execution-summary.json").read_text())
    marks = json.loads((directory / "reviewer-marks.json").read_text())
    manifest = json.loads((directory / "manifest.json").read_text())
    if execution["unattempted"] or len(execution["cases"]) != len(manifest["case_order"]):
        raise ValueError("All assigned cases must finish before final assessment")
    if marks["status"] != "complete":
        raise ValueError("Reviewer marks are still partial")
    tracks = {}
    scored = {}
    for track in "ABC":
        case_ids = [case for case in manifest["case_order"] if case.startswith(track)]
        rows = []
        for case_id in case_ids:
            result = json.loads((directory / case_id / "result.json").read_text())
            if not result.get("finished_at"):
                raise ValueError(f"Case {case_id} is still running")
            mark = marks["cases"].get(case_id)
            if mark is None:
                raise ValueError(f"Missing explicit review for {case_id}")
            predicates = mark["predicate_pass"]
            if any(type(passed) is not bool for passed in predicates):
                raise ValueError(f"Non-binary predicate in {case_id}")
            if track == "C" and len(predicates) != 6:
                raise ValueError(f"Paper case {case_id} needs six explicit criteria")
            critical = mark["critical_errors"]
            success = (
                result["execution_status"] == "completed"
                and bool(predicates)
                and all(predicates)
                and not critical
            )
            answer = directory / case_id / "answer.md"
            text = answer.read_text() if answer.exists() else ""
            excerpts = mark.get("evidence", []) + [item["evidence"] for item in critical]
            for excerpt in excerpts:
                if excerpt not in text:
                    raise ValueError(
                        f"Review excerpt missing from saved answer {case_id}: {excerpt}"
                    )
            row = {
                "case_id": case_id,
                "execution_status": result["execution_status"],
                "score_pass": sum(predicates),
                "score_possible": len(predicates),
                "task_success": success,
                "critical_errors": critical,
                "answer_path": f"{case_id}/answer.md" if text else None,
                "reviewer_code": marks["reviewer_code"],
            }
            if track == "C":
                row["retrieval_criterion_pass"] = predicates[0]
            scored[case_id] = row
            rows.append(row)
        tracks[track] = {
            "assigned": len(case_ids),
            "completed": sum(row["execution_status"] == "completed" for row in rows),
            "task_success": sum(row["task_success"] for row in rows),
            "execution_errors": sum(row["execution_status"] != "completed" for row in rows),
            "score_pass": sum(row["score_pass"] for row in rows),
            "score_possible": sum(row["score_possible"] for row in rows),
            "critical_error_cases": sum(bool(row["critical_errors"]) for row in rows),
            "critical_error_count": sum(len(row["critical_errors"]) for row in rows),
            "cases": rows,
        }
        if track == "C":
            tracks[track]["retrieval_pass"] = sum(row["retrieval_criterion_pass"] for row in rows)
        elif track == "A":
            a_marks = [marks["cases"][case_id] for case_id in case_ids]
            correct = sum(row["correct_cited_claims"] for row in a_marks)
            checkable = sum(row["checkable_claims"] for row in a_marks)
            tracks[track]["citation_precision"] = {
                "correct": correct,
                "checkable": checkable,
                "ratio": correct / checkable if checkable else None,
                "unit": marks["claim_precision_unit"],
            }
            tracks[track]["required_fact_coverage"] = {
                "supported": tracks[track]["score_pass"],
                "expected": tracks[track]["score_possible"],
                "unit": "Archived rubric predicate; multi-element predicate earns one only in full",
            }
            tracks[track]["study_linkage"] = {
                "correct": sum(row["correct_study_linkage"] for row in a_marks),
                "assessed": len(a_marks),
                "unit": "Correct linkage for each case's relevant included/excluded study records",
            }
    pair_decisions = marks.get("matched_pair_decisions", [])
    if len(pair_decisions) != 5:
        raise ValueError("All five paper-family decision pairs need explicit review")
    output = {
        "at": datetime.now(UTC).isoformat(),
        "practice_only": True,
        "phase": "Before fixes; one configured model version and one attempt per case",
        "review_type": marks["review_type"],
        "reviewer_code": marks["reviewer_code"],
        "execution": {
            key: execution[key]
            for key in (
                "assigned",
                "completed",
                "model_requests",
                "known_total_tokens",
                "unknown_usage_calls",
            )
        },
        "tracks": tracks,
        "matched_pair_decisions": {
            "correct": sum(pair["both_correct"] for pair in pair_decisions),
            "assessed": len(pair_decisions),
            "pairs": pair_decisions,
        },
        "limitations": execution["limitations"] + marks.get("limitations", []),
    }
    output["execution"]["answered_below_clean_pass"] = sum(
        row["completed"] - row["task_success"] for row in tracks.values()
    )
    (directory / "assessment.json").write_text(json.dumps(output, indent=2, ensure_ascii=False))
    with (directory / "results.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        fields, data = reader.fieldnames, list(reader)
    for row in data:
        score = scored[row["case_id"]]
        row.update(
            score_pass=score["score_pass"],
            score_possible=score["score_possible"],
            task_success=str(score["task_success"]).lower(),
            critical_error=str(bool(score["critical_errors"])).lower(),
            reviewer_code=marks["reviewer_code"],
            notes="Practice pilot; single assistant assessment; "
            "see reviewer-marks.json for reasons",
        )
    with (directory / "results.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(data)
    print(
        json.dumps(
            {
                "tracks": {
                    track: {
                        key: row[key]
                        for key in (
                            "assigned",
                            "completed",
                            "task_success",
                            "score_pass",
                            "score_possible",
                            "critical_error_cases",
                        )
                    }
                    for track, row in tracks.items()
                },
                "pairs": output["matched_pair_decisions"]["correct"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
