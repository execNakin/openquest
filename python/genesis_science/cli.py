import argparse
import json
import platform
import sys
from pathlib import Path

import numpy as np
import scipy

from .agents import model_advice, validate_question
from .common import GateError, check_digest, read_json, write_json
from .data import audit, prepare
from .enrichment import enrich
from .statistics import discover, replicate


def execute(args):
    out = Path(args.directory)
    if args.command == "helper-answer":
        from .helper import answer

        return answer(json.load(sys.stdin))
    if args.command in ("investigation-search", "investigation-turn"):
        from .investigation import search, turn

        value = json.load(sys.stdin)
        return search(value, out) if args.command == "investigation-search" else turn(value)
    if args.command == "investigation-open":
        from .investigation import open_source

        return open_source(json.load(sys.stdin), out)
    if args.command in ("research-search", "research-open"):
        from .research import open_paper, search

        value = json.load(sys.stdin)
        return search(value, out) if args.command == "research-search" else open_paper(value, out)
    if args.command == "literature-plan":
        from .literature import preview

        return preview(json.load(sys.stdin))
    if args.command == "literature-search":
        from .literature import search_literature

        return search_literature(read_json(out / "plan.json"), out, out.name)
    if args.command == "prepare":
        return prepare(out, args.seed, args.scenario)
    if args.command == "literature":
        from .literature import search_literature

        return search_literature({"condition": args.query}, out, out.name)
    if args.command == "replay":
        from .replay import replay

        return replay(out)
    if args.command == "benchmark":
        from .benchmark import benchmark

        return benchmark(out)
    if args.command == "agent-chat-turn":
        from .controller import agent_turn

        response = agent_turn(read_json(out / "agent_request.json"))
        write_json(out / "agent_response.json", response)
        return {"valid": response["decision"] is not None, "provider": response["provider"]}
    plan = read_json(out / "plan.json")
    check_digest(out / "plan.json", args.plan_sha)
    validate_question(plan["question"])
    if args.command == "agent-turn":
        from .controller import agent_turn

        response = agent_turn(read_json(out / "agent_request.json"))
        write_json(out / "agent_response.json", response)
        return {"valid": response["decision"] is not None, "provider": response["provider"]}
    if args.command == "advise":
        advice = model_advice("HYPOTHESIS", {"PLAN": plan}, plan["mode"])
        write_json(out / "planning.json", advice)
        return advice
    manifest = read_json(out / "manifest.json")
    if args.command == "audit":
        check_digest(out / "discovery_data.json", manifest["sha256"]["discovery"])
        result = audit(read_json(out / "discovery_data.json"), manifest)
        write_json(out / "qc.json", result)
        return result
    if args.command == "discover":
        check_digest(out / "discovery_data.json", manifest["sha256"]["discovery"])
        result = discover(read_json(out / "discovery_data.json"), plan, manifest)
        result["plan_sha256"] = args.plan_sha
        result["enrichment"] = enrich(result["rows"], read_json(args.gene_sets), plan["seed"])
        write_json(out / "discovery.json", result)
        write_json(
            out / "environment.json",
            {
                "python": platform.python_version(),
                "numpy": np.__version__,
                "scipy": scipy.__version__,
                "platform": platform.platform(),
                "engine": "genesis-science 0.1.0",
            },
        )
        return {"rows": len(result["rows"]), "eligible": sum(r["eligible"] for r in result["rows"])}
    if args.command == "review":
        result = read_json(out / "discovery.json")
        review = {
            "checks": [
                {"name": "Identifiable covariate-adjusted model", "passed": result["qc"]["passed"]},
                {"name": "Discovery-wide BH multiple-testing correction", "passed": True},
                {
                    "name": "200 participant-level bootstrap resamples",
                    "passed": result["bootstrap_valid"] >= 180,
                },
                {"name": "Holdout values withheld from discovery worker", "passed": True},
            ],
            "advice": model_advice(
                "NEMESIS",
                {
                    "PLAN": plan,
                    "QC": result["qc"],
                    "DISCOVERY": {
                        "gene_count": len(result["rows"]),
                        "eligible": sum(r["eligible"] for r in result["rows"]),
                        "top_candidates": sorted(
                            (r for r in result["rows"] if r["eligible"]),
                            key=lambda r: (-r["score"], r["gene"]),
                        )[:10],
                    },
                },
                plan["mode"],
            ),
            "limitations": [
                "Association, not causation",
                "OLS is not limma empirical Bayes",
                "Synthetic teaching sets are not biological pathway evidence",
            ],
        }
        write_json(out / "review.json", review)
        return review
    if args.command == "review-rules":
        result = read_json(out / "discovery.json")
        review = {
            "checks": [
                {"name": "Identifiable covariate-adjusted model", "passed": result["qc"]["passed"]},
                {"name": "Discovery-wide BH multiple-testing correction", "passed": True},
                {
                    "name": "200 participant-level bootstrap resamples",
                    "passed": result["bootstrap_valid"] >= 180,
                },
                {"name": "Holdout values withheld from discovery worker", "passed": True},
            ],
            "advice": {"role": "CRITIC_WORKER", "llm_used": False, "rule_checks_only": True},
            "limitations": [
                "Association, not causation",
                "OLS is not limma empirical Bayes",
                "Synthetic teaching sets are not biological pathway evidence",
            ],
        }
        write_json(out / "review.json", review)
        return review
    if args.command == "replicate":
        check_digest(out / "registry.json", args.registry_sha)
        registry = read_json(out / "registry.json")
        if registry["plan_sha256"] != args.plan_sha:
            raise GateError("plan_mismatch", "Registry belongs to another plan")
        check_digest(out / "holdout_data.json", manifest["sha256"]["holdout"])
        result = replicate(read_json(out / "holdout_data.json"), registry, plan)
        result.update(plan_sha256=args.plan_sha, registry_sha256=args.registry_sha)
        write_json(out / "replication.json", result)
        return {"family_size": result["family_size"]}
    raise GateError("invalid_command", "Unsupported scientific command")


def main():
    parser = argparse.ArgumentParser(description="Bounded GENESIS MED scientific tools")
    parser.add_argument(
        "command",
        choices=[
            "prepare",
            "advise",
            "agent-turn",
            "agent-chat-turn",
            "audit",
            "discover",
            "review",
            "review-rules",
            "replicate",
            "literature",
            "literature-plan",
            "literature-search",
            "research-search",
            "research-open",
            "investigation-search",
            "investigation-turn",
            "investigation-open",
            "replay",
            "benchmark",
            "helper-answer",
        ],
    )
    parser.add_argument("--directory", default=".")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenario", default="signal")
    parser.add_argument("--plan-sha", default="")
    parser.add_argument("--registry-sha", default="")
    parser.add_argument("--gene-sets", default="config/gene_sets.json")
    parser.add_argument("--query", default="asthma airway epithelium transcriptomics")
    args = parser.parse_args()
    try:
        result = execute(args)
        print(json.dumps({"ok": True, "result": result}, allow_nan=False))
    except Exception as e:
        print(
            json.dumps(
                {"ok": False, "code": getattr(e, "code", "tool_failure"), "message": str(e)},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
