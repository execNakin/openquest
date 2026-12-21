"""Editable literature plans, independently callable adapters, and auditable search jobs.

No synthesis model is called here. Bibliographic matches do not establish efficacy.
Only fixed public metadata endpoints are contacted; full-text retrieval is not enabled.
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

from .agents import CLINICAL
from .common import GateError
from .literature_http import LiteratureHTTP, SourceError, atomic_json, digest, now
from .literature_records import (
    deduplicate,
    europe_record,
    normalize_doi,
    pubmed_records,
    text,
    title_key,
    trial_record,
    year_of,
)

PLAN_FIELDS = {
    "condition",
    "condition_synonyms",
    "intervention",
    "intervention_synonyms",
    "comparator",
    "outcome",
    "population",
    "date_from",
    "date_to",
    "language",
    "evidence_type",
    "page_size",
    "max_pages",
    "verify_dois",
}
LIMITATIONS = [
    "Search covers the named providers, concepts, filters and bounded pages only. "
    "It is not all medical research.",
    "Metadata and abstracts are untrusted source text. "
    "No clinical recommendation or pooled treatment comparison is produced.",
    "Registry plans and study status are not trial results. Missing information remains unknown.",
    "Crossref verifies deposited bibliography, not study claims. "
    "Only three shortlisted DOIs are checked per run.",
    "Integrity screening uses returned publication types and Crossref update notices only. "
    "Retraction Watch is not installed.",
    "No full text is downloaded. Open-access flags and links do not grant redistribution rights.",
    "No synthesis model or automated evidence grading. Randomization is not inferred from titles.",
]


def validate_plan(value):
    if not isinstance(value, dict) or set(value) - PLAN_FIELDS:
        raise GateError("invalid_search_plan", "Unknown literature plan fields")
    plan = {
        "condition": "",
        "condition_synonyms": [],
        "intervention": "",
        "intervention_synonyms": [],
        "comparator": "",
        "outcome": "",
        "population": "",
        "date_from": None,
        "date_to": None,
        "language": "",
        "evidence_type": "all",
        "page_size": 5,
        "max_pages": 1,
        "verify_dois": True,
    } | value
    for key in ("condition", "intervention", "comparator", "outcome", "population", "language"):
        item = plan[key]
        if not isinstance(item, str) or len(item) > 160 or any(ord(c) < 32 for c in item):
            raise GateError("invalid_search_plan", f"Invalid {key}")
        plan[key] = item.strip()
    if not 2 <= len(plan["condition"]) <= 160:
        raise GateError("invalid_search_plan", "Enter a disease or condition (2–160 characters)")
    for key in ("condition_synonyms", "intervention_synonyms"):
        if not isinstance(plan[key], list) or len(plan[key]) > 5:
            raise GateError("invalid_search_plan", "Use at most five aliases per concept")
        for item in plan[key]:
            if (
                not isinstance(item, str)
                or not 1 <= len(item.strip()) <= 100
                or any(ord(c) < 32 for c in item)
            ):
                raise GateError("invalid_search_plan", "Invalid concept alias")
        plan[key] = list(dict.fromkeys(item.strip() for item in plan[key]))
    content = " ".join(str(plan[k]) for k in PLAN_FIELDS if k in plan)
    if CLINICAL.search(content) or re.search(r"\b[\w.+-]+@[\w.-]+\.\w+\b", content):
        raise GateError(
            "clinical_request",
            "Use general research concepts only; no patient or personal information",
        )
    for key in ("date_from", "date_to"):
        item = plan[key]
        if item is not None and (type(item) is not int or not 1900 <= item <= 2200):
            raise GateError("invalid_search_plan", "Date limits must be years from 1900 to 2200")
    if plan["date_from"] and plan["date_to"] and plan["date_from"] > plan["date_to"]:
        raise GateError("invalid_search_plan", "The date range is reversed")
    if plan["language"] and not re.fullmatch(r"[A-Za-z]{2,20}", plan["language"]):
        raise GateError("invalid_search_plan", "Language must be a name or code, such as english")
    if plan["evidence_type"] not in ("all", "systematic_review", "clinical_trial"):
        raise GateError("invalid_search_plan", "Unsupported evidence filter")
    if type(plan["page_size"]) is not int or plan["page_size"] not in (5, 10, 20):
        raise GateError("invalid_search_plan", "Page size must be 5, 10 or 20")
    if type(plan["max_pages"]) is not int or plan["max_pages"] not in (1, 2):
        raise GateError("invalid_search_plan", "Choose one or two pages per branch")
    if type(plan["verify_dois"]) is not bool:
        raise GateError("invalid_search_plan", "Invalid DOI verification setting")
    return plan


def quoted(value):
    # Concepts are literal phrases. User text cannot inject provider query operators/fields.
    return '"' + value.replace('"', " ").replace("\\", " ") + '"'


def queries(plan):
    condition = [plan["condition"], *plan["condition_synonyms"]]
    treatment = list(filter(None, [plan["intervention"], *plan["intervention_synonyms"]]))
    focused = [treatment, [plan["comparator"]], [plan["outcome"]], [plan["population"]]]
    focused = [list(filter(None, group)) for group in focused if any(group)]

    def group(values, provider, mesh=False):
        if provider == "pubmed":
            terms = [quoted(v) + "[Title/Abstract]" for v in values]
            if mesh:
                terms += [quoted(v) + "[MeSH Terms]" for v in values]
        else:
            terms = ["TITLE_ABS:" + quoted(v) for v in values]
            if mesh:
                terms += ["MESH:" + quoted(v) for v in values]
        return "(" + " OR ".join(terms) + ")"

    output = {}
    for provider in ("europe_pmc", "pubmed"):
        base = group(condition, provider, mesh=True)
        filters = []
        if plan["date_from"] or plan["date_to"]:
            lo, hi = plan["date_from"] or 1900, plan["date_to"] or 2200
            filters.append(
                f"{lo}:{hi}[dp]"
                if provider == "pubmed"
                else f"FIRST_PDATE:[{lo}-01-01 TO {hi}-12-31]"
            )
        if plan["language"]:
            filters.append(
                quoted(plan["language"]) + "[Language]"
                if provider == "pubmed"
                else "LANG:" + quoted(plan["language"])
            )
        if plan["evidence_type"] == "systematic_review":
            filters.append(
                "systematic[sb]" if provider == "pubmed" else 'PUB_TYPE:"systematic review"'
            )
        elif plan["evidence_type"] == "clinical_trial":
            filters.append(
                '"Clinical Trial"[Publication Type]'
                if provider == "pubmed"
                else 'PUB_TYPE:"clinical trial"'
            )

        def assemble(extra, base=base, provider=provider, filters=filters):
            return " AND ".join([base, *[group(v, provider) for v in extra], *filters])

        # Focused results first. An identical broad branch is not fetched twice.
        output[provider] = [
            {"branch": "focused" if focused else "broad", "query": assemble(focused)}
        ]
        if focused:
            output[provider].append({"branch": "broad", "query": assemble([])})
    params = {"query.cond": " OR ".join(quoted(v) for v in condition)}
    if treatment:
        params["query.intr"] = " OR ".join(quoted(v) for v in treatment)
    # Do not silently translate publication dates/language/outcome into registry exclusions.
    output["clinical_trials"] = [{"branch": "registry", "query": params}]
    output["crossref"] = [
        {"branch": "doi_verification", "query": "Up to three returned article DOIs"}
    ]
    return output


def preview(value, *, public_only=False):
    plan = validate_plan(value)
    warnings = [
        "Concepts are editable literal phrases. Automatic MeSH/RxNorm expansion is not enabled.",
        "Broad search omits intervention/comparator/outcome/population concepts. "
        "Both branches retain the selected publication filters.",
        "Registry search applies condition and intervention only. "
        "Publication date, language and article-type filters do not apply to trial registrations.",
        "Only general public research concepts may be sent to external providers.",
    ]
    if not public_only and not os.getenv("NCBI_CONTACT_EMAIL"):
        warnings.append("PubMed requires NCBI_CONTACT_EMAIL with the registered project contact.")
    if not plan["verify_dois"]:
        warnings.append("Crossref DOI verification is disabled in this plan.")
    return {
        "query_plan": plan,
        "queries": queries(plan),
        "warnings": warnings,
        "plan_sha256": digest(plan),
        "limits": {
            "max_calls": 18,
            "deadline_seconds": 50,
            "max_pages_per_branch": plan["max_pages"],
            "page_size": plan["page_size"],
        },
    }


def provider_summary(provider, compiled):
    return {
        "provider": provider,
        "queries": compiled,
        "status": "ok",
        "result_count": 0,
        "total_available": None,
        "error_code": None,
        "pages": [],
        "capped": False,
        "started_at": now(),
        "finished_at": None,
        "excluded_records": [],
    }


def finish(summary, records, error=None):
    summary.update(result_count=len(records), finished_at=now())
    if error:
        summary.update(status="partial" if records else "unavailable", error_code=error)
    elif summary["excluded_records"]:
        summary.update(status="partial", error_code="malformed_records_excluded")
    return records, summary


def europe_pmc(client, plan, compiled):
    summary, records = provider_summary("europe_pmc", compiled), []
    try:
        totals = {}
        for branch in compiled:
            cursor = "*"
            for _ in range(plan["max_pages"]):
                payload, meta = client.json(
                    "europe_pmc",
                    "search",
                    {
                        "query": branch["query"],
                        "format": "json",
                        "resultType": "core",
                        "pageSize": plan["page_size"],
                        "cursorMark": cursor,
                    },
                )
                entries = payload["resultList"]["result"]
                if not isinstance(entries, list):
                    raise SourceError("malformed_response")
                totals[branch["branch"]] = payload.get("hitCount")
                following = payload.get("nextCursorMark")
                summary["pages"].append(
                    {
                        "branch": branch["branch"],
                        "cursor": cursor,
                        "next_cursor": following,
                        "count": len(entries),
                        **meta,
                    }
                )
                for item in entries:
                    try:
                        records.append(europe_record(item, meta))
                    except (SourceError, KeyError, TypeError, AttributeError):
                        summary["excluded_records"].append(
                            {"provider": "europe_pmc", "reason": "malformed_record"}
                        )
                if not entries or not following or following == cursor:
                    break
                cursor = following
            summary["capped"] |= bool(
                entries and following and following != summary["pages"][-1]["cursor"]
            )
        summary["total_available"] = totals
        return finish(summary, records)
    except (KeyError, TypeError, ValueError, AttributeError):
        return finish(summary, records, "malformed_response")
    except SourceError as error:
        return finish(summary, records, error.code)


def pubmed(client, plan, compiled):
    summary, records = provider_summary("pubmed", compiled), []
    contact = os.getenv("NCBI_CONTACT_EMAIL", "")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact):
        return finish(summary, records, "contact_required")
    identity = {"tool": "genesis_med", "email": contact}
    if key := os.getenv("NCBI_API_KEY"):
        identity["api_key"] = key
    try:
        totals = {}
        for branch in compiled:
            branch_capped = False
            for page in range(plan["max_pages"]):
                offset = page * plan["page_size"]
                payload, meta = client.json(
                    "pubmed",
                    "esearch.fcgi",
                    identity
                    | {
                        "db": "pubmed",
                        "term": branch["query"],
                        "retmode": "json",
                        "retstart": offset,
                        "retmax": plan["page_size"],
                    },
                )
                result = payload["esearchresult"]
                if result.get("errorlist"):
                    summary.setdefault("query_warnings", []).append(result["errorlist"])
                ids = result["idlist"]
                if not isinstance(ids, list) or any(not re.fullmatch(r"\d+", i) for i in ids):
                    raise SourceError("malformed_response")
                count = int(result["count"])
                totals[branch["branch"]] = count
                summary["pages"].append(
                    {
                        "branch": branch["branch"],
                        "retstart": offset,
                        "count": len(ids),
                        "query_translation": result.get("querytranslation"),
                        **meta,
                    }
                )
                if ids:
                    body, fetched = client.get(
                        "pubmed",
                        "efetch.fcgi",
                        identity
                        | {
                            "db": "pubmed",
                            "id": ",".join(ids),
                            "retmode": "xml",
                        },
                    )
                    items, excluded = pubmed_records(body, fetched)
                    records.extend(items)
                    summary["excluded_records"].extend(excluded)
                branch_capped = bool(ids and offset + len(ids) < count)
                if not branch_capped:
                    break
            summary["capped"] |= branch_capped
        summary["total_available"] = totals
        return finish(summary, records)
    except (KeyError, TypeError, ValueError, AttributeError):
        return finish(summary, records, "malformed_response")
    except SourceError as error:
        return finish(summary, records, error.code)


def clinical_trials(client, plan, compiled):
    summary, records = provider_summary("clinical_trials", compiled), []
    token = None
    try:
        for _ in range(plan["max_pages"]):
            params = compiled[0]["query"] | {
                "format": "json",
                "pageSize": plan["page_size"],
                "countTotal": "true",
            }
            if token:
                params["pageToken"] = token
            payload, meta = client.json("clinical_trials", "studies", params)
            studies = payload["studies"]
            if not isinstance(studies, list):
                raise SourceError("malformed_response")
            following = payload.get("nextPageToken")
            summary["total_available"] = payload.get("totalCount")
            summary["pages"].append(
                {"page_token": token, "next_page_token": following, "count": len(studies), **meta}
            )
            for study in studies:
                try:
                    records.append(trial_record(study, meta))
                except (SourceError, KeyError, TypeError, AttributeError):
                    summary["excluded_records"].append(
                        {"provider": "clinical_trials", "reason": "malformed_record"}
                    )
            if not following or following == token or not studies:
                break
            token = following
        summary["capped"] = bool(following and studies)
        return finish(summary, records)
    except (KeyError, TypeError, ValueError, AttributeError):
        return finish(summary, records, "malformed_response")
    except SourceError as error:
        return finish(summary, records, error.code)


def crossref_lookup(client, doi):
    doi = normalize_doi(doi)
    if not doi:
        raise SourceError("invalid_doi")
    params = {}
    if contact := (
        None if getattr(client, "anonymous", False) else os.getenv("CROSSREF_CONTACT_EMAIL")
    ):
        params["mailto"] = contact
    payload, meta = client.json("crossref", "works/" + quote(doi, safe=""), params)
    raw = payload.get("message")
    if not isinstance(raw, dict) or normalize_doi(raw.get("DOI")) != doi:
        raise SourceError("doi_metadata_mismatch")
    return raw, meta


def verify_dois(client, records, enabled):
    summary = provider_summary("crossref", [{"branch": "doi_verification", "query": []}])
    if not enabled:
        summary.update(status="omitted", error_code="disabled_in_plan", finished_at=now())
        return summary
    shortlist = [r for r in records if r["record_type"] == "article" and r["doi"]][:3]
    if not shortlist:
        summary.update(status="omitted", error_code="no_article_dois", finished_at=now())
        return summary
    errors = []
    for candidate in shortlist:
        doi = candidate["doi"]
        summary["queries"][0]["query"].append(doi)
        try:
            raw, meta = crossref_lookup(client, doi)
            titles = raw.get("title", [])
            registered_title = text(titles[0]) if titles else None
            parts = raw.get("published", {}).get("date-parts", [[]])
            registered_year = year_of(parts[0][0]) if parts and parts[0] else None
            title_matches = bool(
                registered_title and title_key(registered_title) == title_key(candidate["title"])
            )
            year_matches = (
                candidate["year"] == registered_year
                if candidate["year"] and registered_year
                else None
            )
            candidate["doi_verification"] = {
                "status": "matched"
                if title_matches and year_matches is True
                else "review_required",
                "title": registered_title,
                "year": registered_year,
                "title_matches": title_matches,
                "year_matches": year_matches,
                "source": "crossref",
                **meta,
            }
            if not title_matches or year_matches is False:
                candidate["metadata_conflicts"].append(
                    {
                        "provider": "crossref",
                        "field": "title_or_year",
                        "title": registered_title,
                        "year": registered_year,
                    }
                )
            candidate["provenance"].append(
                {
                    "provider": "crossref",
                    "source_record_url": "https://api.crossref.org/works/" + quote(doi, safe=""),
                    "raw_payload_hash": digest(raw),
                    "fields": ["doi_verification"],
                    **meta,
                }
            )
            candidate["crossref_updates"] = raw.get("update-to", [])
            # An update-to notice refers to the older work. Do not label the notice itself
            # as the retracted original. Retraction Watch remains a separate future check.
            summary["result_count"] += 1
        except SourceError as error:
            candidate["doi_verification"] = {"status": "unavailable", "error_code": error.code}
            errors.append(error.code)
        except (KeyError, TypeError, ValueError, AttributeError):
            candidate["doi_verification"] = {
                "status": "unavailable",
                "error_code": "malformed_response",
            }
            errors.append("malformed_response")
    summary["capped"] = len([r for r in records if r["doi"]]) > 3
    summary["finished_at"] = now()
    if errors:
        summary.update(
            status="partial" if summary["result_count"] else "unavailable", error_code=errors[0]
        )
    return summary


def search_literature(value, directory, run_id, *, client=None, public_only=False, persist=True):
    reviewed = preview(value, public_only=public_only)
    plan, compiled = reviewed["query_plan"], reviewed["queries"]
    directory = Path(directory)
    started = now()
    if client is None:
        with LiteratureHTTP(directory.parent / "cache", anonymous=public_only) as http:
            return search_literature(
                plan, directory, run_id, client=http, public_only=public_only, persist=persist
            )
    raw_records, providers = [], []
    adapters = {"europe_pmc": europe_pmc, "pubmed": pubmed, "clinical_trials": clinical_trials}
    if public_only:
        adapters.pop("pubmed")
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {
            pool.submit(fn, client, plan, compiled[name]): name for name, fn in adapters.items()
        }
        result_map = {}
        for future in as_completed(jobs):
            name = jobs[future]
            try:
                result_map[name] = future.result()
            except Exception:
                # Never expose exception strings, request URLs or credentials to the browser.
                result_map[name] = finish(
                    provider_summary(name, compiled[name]), [], "adapter_failure"
                )
    for name in adapters:
        items, summary = result_map[name]
        raw_records.extend(items)
        providers.append(summary)
    if persist:
        atomic_json(directory / "normalized_sources.json", raw_records)
        source_sha256 = digest((directory / "normalized_sources.json").read_bytes())
    records, links = deduplicate(raw_records)
    providers.append(verify_dois(client, records, plan["verify_dois"]))
    excluded = [item for summary in providers for item in summary["excluded_records"]]
    for item in records:
        item["query_run_id"] = run_id
        if item["integrity_status"] in ("retracted", "retraction_notice"):
            excluded.append(
                {
                    "record_id": item["record_id"],
                    "reason": item["integrity_status"],
                    "excluded_from": "synthesis",
                }
            )
    failures = any(p["status"] in ("unavailable", "partial") for p in providers)
    run = {
        "schema_version": 1,
        "run_id": run_id,
        "query_plan": plan,
        "plan_sha256": reviewed["plan_sha256"],
        "artifacts_sha256": {"normalized_sources.json": source_sha256} if persist else {},
        "searched_at": started,
        "finished_at": now(),
        "status": "partial" if failures and records else "unavailable" if failures else "ok",
        "providers": providers,
        "records": records,
        "excluded_records": excluded,
        "deduplication_links": links,
        "limitations": LIMITATIONS + reviewed["warnings"],
        "request_log": client.audit,
        "call_counts": client.counts,
        "untrusted_content": True,
        "llm_used": False,
        "integrity_checks": [
            "Source publication types",
            "Crossref deposited updates (shortlist only)",
        ],
        "omitted_providers": [
            *(["PubMed (not requested in public no-credentials mode)"] if public_only else []),
            "OpenAlex",
            "Semantic Scholar",
            "MeSH/RxNorm lookup",
            "PMC ID Converter",
            "Unpaywall",
            "Retraction Watch dataset",
            "OpenCitations",
            "Repository and regulatory extensions",
        ],
    }
    if not persist:
        run["normalized_sources"] = raw_records
    if public_only:
        run["access_mode"] = "public_no_credentials"
    if persist:
        atomic_json(directory / "search.json", run)
    return run
