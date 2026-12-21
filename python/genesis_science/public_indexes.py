"""Anonymous, bounded metadata searches for OpenQuest investigations."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

from .literature_http import SourceError
from .literature_records import normalize_doi, record, text

INDEXES = {
    "openaire",
    "doaj",
    "datacite",
    "dblp",
    "biostudies",
    "opencitations",
    "biorxiv",
    "medrxiv",
}


def items(value):
    if not isinstance(value, list):
        raise SourceError("malformed_response")
    return value


def convert(provider, raw, meta):
    if provider == "openaire":
        pids = {p["scheme"]: p["value"] for p in raw.get("pids") or []}
        doi = normalize_doi(pids.get("doi"))
        return record(
            provider,
            raw,
            meta,
            raw["mainTitle"],
            "https://doi.org/" + quote(doi)
            if doi
            else "https://explore.openaire.eu/search/publication?articleId="
            + quote(raw["id"], safe=""),
            doi=pids.get("doi"),
            pmid=pids.get("pmid"),
            year=raw.get("publicationDate"),
            authors=[a["fullName"] for a in raw.get("authors") or [] if a.get("fullName")],
            publication_type=[i["type"] for i in raw.get("instances") or [] if i.get("type")],
            description=text((raw.get("descriptions") or [None])[0]),
        )
    if provider == "doaj":
        bib = raw["bibjson"]
        ids = {i["type"]: i["id"] for i in bib.get("identifier", [])}
        return record(
            provider,
            raw,
            meta,
            bib["title"],
            "https://doaj.org/article/" + quote(raw["id"], safe=""),
            doi=ids.get("doi"),
            year=bib.get("year"),
            abstract=text(bib.get("abstract")),
            authors=[a["name"] for a in bib.get("author", []) if a.get("name")],
            journal_or_registry=bib.get("journal", {}).get("title"),
            open_access_status="open",
        )
    if provider == "datacite":
        a = raw["attributes"]
        doi = normalize_doi(raw["id"])
        if not doi or a["types"]["resourceTypeGeneral"].lower() != "dataset":
            raise SourceError("invalid_dataset")
        return record(
            provider,
            raw,
            meta,
            a["titles"][0]["title"],
            "https://doi.org/" + quote(doi),
            doi=doi,
            record_type="dataset",
            evidence_type="dataset_metadata",
            year=a.get("publicationYear"),
            authors=[c["name"] for c in a.get("creators", []) if c.get("name")],
        )
    if provider == "biostudies":
        if str(raw.get("isPublic")).lower() != "true" or not re.fullmatch(
            r"[A-Za-z0-9_-]+", raw["accession"]
        ):
            raise SourceError("invalid_accession")
        return record(
            provider,
            raw,
            meta,
            raw["title"],
            "https://www.ebi.ac.uk/biostudies/studies/" + raw["accession"],
            year=raw.get("release_date"),
            record_type="study",
            evidence_type="study_metadata",
            study_id=raw["accession"],
        )
    if provider == "dblp":
        info = raw["info"]
        authors = info.get("authors", {}).get("author", [])
        if not isinstance(authors, list):
            authors = [authors]
        return record(
            provider,
            raw,
            meta,
            info["title"],
            "https://dblp.org/rec/" + quote(info["key"]),
            doi=info.get("doi"),
            year=info.get("year"),
            journal_or_registry=info.get("venue"),
            authors=[a["text"] if isinstance(a, dict) else a for a in authors],
        )
    doi = normalize_doi(raw["doi"])
    if not doi or raw["server"].lower() != provider:
        raise SourceError("invalid_preprint")
    return record(
        provider,
        raw,
        meta,
        raw["title"],
        "https://doi.org/" + quote(doi),
        doi=doi,
        authors=[v.strip() for v in raw.get("authors", "").split(";") if v.strip()],
        year=raw.get("date"),
        published_date=raw.get("date"),
        abstract=text(raw.get("abstract")),
        publication_type=["preprint"],
        journal_or_registry=raw["server"],
        version=raw.get("version"),
    )


def citation_search(client, result, crossref_record):
    parts = result["query"].strip().split(maxsplit=1)
    direction, seed = parts if len(parts) == 2 else ("citations", result["query"])
    doi = normalize_doi(seed)
    if (
        direction not in ("citations", "references")
        or not doi
        or not re.fullmatch(r"10\.\d{4,9}/[\w.();:+-]+", doi)
    ):
        raise SourceError("expected_citations_or_references_and_doi")
    result["parameters"] = {"direction": direction, "doi": doi}
    body, meta = client.get("opencitations", f"{direction}/doi:{quote(doi)}", {})
    edges = items(json.loads(body))
    result["total_available"] = len(edges)
    selected = {}
    for edge in edges:

        def get_id(field, edge=edge):
            return next(
                (normalize_doi(v) for v in edge[field].split() if v.startswith("doi:")), None
            )

        citing, cited = get_id("citing"), get_id("cited")
        source, target = (cited, citing) if direction == "citations" else (citing, cited)
        if source == doi and target and re.fullmatch(r"10\.\d{4,9}/[\w.();+-]+", target):
            selected[target] = {
                "citing": citing,
                "cited": cited,
                "oci": edge["oci"],
                "origin": meta,
            }
        if len(selected) == 8:
            break
    result["citation_edges"] = list(selected.values())
    result["limitations"].append(
        "Crossref supplies titles. Citations alone cannot establish support or contradiction."
    )
    if not selected:
        if edges:
            raise SourceError("no_resolvable_doi")
        return
    data, meta = client.json(
        "crossref", "works", {"filter": ",".join("doi:" + d for d in selected), "rows": 8}
    )
    for raw in items(data["message"]["items"])[:8]:
        if normalize_doi(raw.get("DOI")) in selected:
            result["normalized_sources"].append(crossref_record(raw, meta))
    if len(result["normalized_sources"]) < len(selected):
        result["excluded_records"].append({"reason": "incomplete_crossref_metadata"})


def search_index(client, result, crossref_record):
    provider, query = result["provider"], result["query"]
    if provider == "opencitations":
        return citation_search(client, result, crossref_record)
    terms = re.findall(r"[\w-]+", query)[:20]
    q = " ".join(terms)
    if not q:
        raise SourceError("missing_keywords")
    routes = {
        "openaire": (
            "research-products",
            {"filter": "type:publication", "search": q, "page_size": 8},
        ),
        "doaj": (quote(q, safe=""), {"pageSize": 8}),
        "datacite": ("dois", {"query": q, "resource-type-id": "dataset", "page[size]": 8}),
        "dblp": ("api", {"q": q, "format": "json", "h": 8}),
        "biostudies": ("search", {"query": q, "pageSize": 8}),
    }
    if provider in ("biorxiv", "medrxiv"):
        end = datetime.now(UTC).date()
        start = end - timedelta(days=6)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", terms[0]):
            start = end = date.fromisoformat(terms.pop(0))
        path, params = f"{start}/{end}/0/json", {}
        result["limitations"].append(
            "First feed page filtered locally. Preprints have no presumed peer review."
        )
    else:
        path, params = routes[provider]
    result["parameters"] = {"path": path, "params": params}
    body, meta = client.get(provider, path, params, read_timeout=20)
    data = json.loads(body)
    if provider == "openaire":
        rows, total = data["results"], data["header"]["numFound"]
    elif provider == "doaj":
        rows, total = data["results"], data["total"]
    elif provider == "datacite":
        rows, total = data["data"], data["meta"]["total"]
    elif provider == "biostudies":
        rows, total = data["hits"], data["totalHits"]
        result["total_is_exact"] = data.get("isTotalHitsExact", False)
    elif provider == "dblp":
        hits = data["result"]["hits"]
        rows, total = hits.get("hit", []), hits["@total"]
    else:
        info = data["messages"][0]
        if info["status"] != "ok":
            raise SourceError("feed_unavailable")
        feed = items(data["collection"])
        result["feed_total"] = int(info["total"])
        rows = [
            r
            for r in feed
            if all(
                term.casefold() in f"{r.get('title', '')} {r.get('abstract', '')}".casefold()
                for term in terms
            )
        ]
        result["capped"] = len(rows) > 8 or result["feed_total"] > len(feed)
        total = None
    result["total_available"] = int(total) if total is not None else None
    for raw in items(rows)[:8]:
        try:
            result["normalized_sources"].append(convert(provider, raw, meta))
        except (SourceError, ValueError, IndexError, KeyError, AttributeError, TypeError):
            result["excluded_records"].append({"reason": "malformed_record"})
    if rows and not result["normalized_sources"]:
        raise SourceError("no_valid_records")
