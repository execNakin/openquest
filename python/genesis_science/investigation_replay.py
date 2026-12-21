"""Offline audit of a general-research export; never retrieve, infer or run experiments."""

import hashlib
import json
from pathlib import Path

from .common import GateError


def verify(condition, message):
    if not condition:
        raise GateError("research_bundle_mismatch", message)


def replay(directory):
    root = Path(directory)
    inventory = json.loads((root / "checksums.json").read_text())
    expected = {
        "investigation.json",
        "plan.json",
        "queries.json",
        "coverage.json",
        "sources.json",
        "documents.json",
        "evidence_map.json",
        "exclusions.json",
        "ideas.json",
        "report.json",
        "citation_audit.json",
        "resource_use.json",
        "action_history.json",
        "report.md",
    }
    verify(
        set(inventory) in (expected, expected | {"medical_review.json"}),
        "Unexpected export inventory",
    )
    for name, digest in inventory.items():
        verify(Path(name).name == name and not (root / name).is_symlink(), "Unsafe inventory path")
        verify(
            hashlib.sha256((root / name).read_bytes()).hexdigest() == digest,
            f"File checksum mismatch: {name}",
        )

    def read(name):
        return json.loads((root / name).read_text())

    snapshot, history = read("investigation.json"), read("action_history.json")
    verify(bool(history), "Missing research history")
    previous, prior = "GENESIS-RESEARCH", None
    for revision, entry in enumerate(history):
        payload = entry["canonical_payload"]
        original = json.loads(payload)
        verify(
            hashlib.sha256(payload.encode()).hexdigest() == entry["hash"],
            "Research history hash mismatch",
        )
        verify(
            original == {k: v for k, v in entry.items() if k not in {"hash", "canonical_payload"}},
            "Altered parsed history",
        )
        verify(
            original["id"] == snapshot["id"]
            and original["revision"] == revision
            and original["previous_hash"] == previous,
            "Research history chain mismatch",
        )
        state = original["state"]
        if prior is not None:
            for key in ("sources", "searches", "documents", "exclusions"):
                verify(
                    state[key][: len(prior[key])] == prior[key],
                    f"Immutable {key} observation changed",
                )
            verify(
                all(state["usage"][key] >= value for key, value in prior["usage"].items()),
                "Consumed resources were refunded",
            )
        previous, prior = entry["hash"], state
    verify(
        snapshot
        == {
            "id": history[-1]["id"],
            "revision": len(history) - 1,
            "head_hash": previous,
            "state": prior,
        },
        "Snapshot is not the ledger head",
    )
    for name, key in {
        "plan": "plan",
        "queries": "searches",
        "sources": "sources",
        "documents": "documents",
        "evidence_map": "evidence",
        "exclusions": "exclusions",
        "ideas": "ideas",
        "report": "report",
        "resource_use": "usage",
    }.items():
        verify(read(name + ".json") == prior[key], f"Export disagrees with ledger: {name}")

    sources = {source["record_id"]: source for source in prior["sources"]}
    verify(len(sources) == len(prior["sources"]), "Duplicate addressable source IDs")

    def canonical(identity):
        return sources[identity].get("canonical_id", identity)

    def excluded(identity):
        for row in reversed(prior["exclusions"]):
            if canonical(row["source_id"]) == canonical(identity):
                return row["excluded"]
        return False

    def retracted(source):
        def same(row):
            return row["record_id"] == source["record_id"] or any(
                isinstance(source.get(key), str) and source[key] == row.get(key)
                for key in ("doi", "pmid", "pmcid", "arxiv_id")
            )

        return source.get("integrity_status") in {"retracted", "retraction_notice"} or any(
            same(row) and row.get("integrity_status") in {"retracted", "retraction_notice"}
            for search in prior["searches"]
            for row in search["records"]
        )

    invalid = []
    for evidence in prior["evidence"]:
        source = sources.get(evidence["source_id"])
        if source is None:
            invalid.append(evidence["id"])
            continue
        locator = evidence["locator"]
        content = (
            source.get(locator)
            if locator in {"title", "abstract"}
            else next(
                (
                    passage["text"]
                    for doc in reversed(prior["documents"])
                    if doc["record_id"] == evidence["source_id"]
                    for passage in doc.get("passages", [])
                    if passage["locator"] == locator
                ),
                None,
            )
        )
        if (
            not isinstance(content, str)
            or evidence["quote"] not in content
            or excluded(evidence["source_id"])
            or retracted(source)
            or evidence["relation"] not in {"support", "conflict", "indirect", "limitation"}
            or locator == "title"
            and evidence["relation"] not in {"indirect", "limitation"}
        ):
            invalid.append(evidence["id"])
    audit = read("citation_audit.json")
    evidence = {item["id"]: item for item in prior["evidence"]}

    def refs_valid(identities):
        return bool(identities) and all(
            key in evidence and key not in invalid for key in identities
        )

    issues = bool(invalid) or any(not refs_valid(i["evidence_ids"]) for i in prior["ideas"])
    medical = prior["brief"].get("research_mode") == "medical"
    verify(
        ("medical_review.json" in inventory) == medical,
        "Medical review export is missing or unexpected",
    )
    saved_review = prior.get("medical_review")
    if medical:
        verify(read("medical_review.json") == saved_review, "Medical review disagrees with ledger")
    medical_valid = False
    if saved_review:
        ideas = [
            {k: v for k, v in i.items() if k not in {"selected", "proposal"}}
            for i in prior["ideas"]
        ]
        basis = {k: prior[k] for k in ("brief", "plan", "sources", "evidence", "exclusions")}
        basis["ideas"] = ideas
        digest = hashlib.sha256(
            json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        review = saved_review["review"]
        appraisals, comparisons = review["appraisals"], review["comparisons"]
        medical_valid = (
            saved_review["basis_sha256"] == digest
            and len(comparisons) == len(prior["ideas"]) >= 2
            and {c["idea_id"] for c in comparisons} == {i["id"] for i in prior["ideas"]}
            and all(refs_valid(c["evidence_ids"]) for c in comparisons)
            and review["selected_idea_id"] in {i["id"] for i in prior["ideas"]}
            and len(appraisals) == len(evidence)
            and {a["evidence_id"] for a in appraisals} == set(evidence)
            and len({canonical(e["source_id"]) for e in evidence.values()}) >= 3
            and any(e["relation"] in {"conflict", "limitation"} for e in evidence.values())
            and all(
                a["evidence_id"] in evidence
                and evidence[a["evidence_id"]]["locator"] != "title"
                and a["study_type"]
                in {
                    "systematic_review",
                    "randomized_trial",
                    "observational",
                    "preclinical",
                    "registry",
                    "unassessed",
                }
                and (
                    sources[evidence[a["evidence_id"]]["source_id"]].get("source_database")
                    != "clinical_trials"
                    or a["study_type"] == "registry"
                )
                for a in appraisals
            )
            and 2 <= len(review["critical_challenges"]) <= 8
            and all(refs_valid(c["evidence_ids"]) for c in review["critical_challenges"])
        )
        issues |= not medical_valid
    report = prior["report"]
    if report:
        kinds = {
            "source_facts",
            "synthesis",
            "speculative_ideas",
            "proposed_experiments",
            "limitations",
        }
        issues |= not kinds.issubset({section["kind"] for section in report["sections"]})
        for section in report["sections"]:
            citations = section["citations"]
            issues |= section["kind"] not in kinds
            if section["kind"] != "limitations" or citations:
                issues |= not refs_valid(citations)
            if section["kind"] == "source_facts":
                issues |= (
                    len(citations) != 1
                    or evidence.get(citations[0], {}).get("quote") != section["text"]
                )
    verify(audit["valid"] == (not issues), "Citation audit disagrees with saved references")
    verify(
        audit["quoted_evidence_count"] == len(evidence) and audit["report_present"] == bool(report),
        "Citation audit inventory mismatch",
    )
    successful = [s for s in prior["searches"] if s["status"] in {"ok", "partial"}]
    branches = {s["branch_id"] for s in successful}
    included = {
        canonical(key)
        for key, source in sources.items()
        if not excluded(key) and not retracted(source)
    }
    plan, coverage = prior["plan"], read("coverage.json")
    computed = {
        "successful_rounds": len(successful),
        "searched_branches": len(branches),
        "included_sources": len(included),
        "required_rounds": plan["min_rounds"],
        "required_sources": plan["min_sources"],
        "questions": plan["questions"],
        "gaps": prior["gaps"],
        "exhaustive": False,
        "criteria_met": len(successful) >= plan["min_rounds"]
        and len(branches) >= 2
        and len(included) >= plan["min_sources"],
    }
    verify(
        all(coverage.get(key) == value for key, value in computed.items()),
        "Coverage disagrees with saved observations",
    )
    if medical and prior["status"] == "completed":
        selected = [i for i in prior["ideas"] if i["selected"]]
        cited = {c for s in (report or {}).get("sections", []) for c in s["citations"]}
        verify(
            medical_valid
            and not issues
            and computed["criteria_met"]
            and len(selected) == 1
            and selected[0]["proposal"]
            and selected[0]["id"] == saved_review["review"]["selected_idea_id"]
            and not any(g.startswith("Search has not started") for g in prior["gaps"])
            and len({canonical(evidence[c]["source_id"]) for c in cited}) >= 3,
            "Completed medical investigation lacks reviewed selection, current gaps "
            "or cited evidence",
        )
    return {
        "verified": True,
        "kind": "general_research_audit",
        "revision": len(history) - 1,
        "sources": len(sources),
        "queries": len(prior["searches"]),
        "status": prior["status"],
        "citation_audit_valid": audit["valid"],
        "medical_review_current": medical_valid if medical else None,
        "invalid_current_evidence": invalid,
        "recomputed": False,
        "network_calls": 0,
        "model_calls": 0,
        "notice": "Hashes, history, original observations and citation locators audited. "
        "No new research, semantic entailment, novelty or scientific validation.",
    }
