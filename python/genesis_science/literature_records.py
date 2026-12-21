"""Canonical, source-backed publication records and conservative work deduplication."""

import html
import re
from urllib.parse import quote, unquote

from defusedxml import ElementTree as ET

from .literature_http import SourceError, digest, now


def text(value):
    """Strip markup without interpreting it. UI still escapes this plain text."""
    if not isinstance(value, str):
        return None
    value = re.sub(r"<[^>]*>", " ", value)
    return " ".join(html.unescape(value).split()) or None


def normalize_doi(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    prefixes = ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/")
    if prefix := next((p for p in prefixes if value.lower().startswith(p)), None):
        value = unquote(value[len(prefix) :])
    elif value.lower().startswith("doi:"):
        value = value[4:].strip()
    # Punctuation, including trailing punctuation, can be part of a DOI. Never rstrip it.
    if re.fullmatch(r"10\.\d{4,9}/\S+", value, flags=re.I):
        return value.lower()
    return None


def identifier(value, pattern):
    value = str(value).strip() if value is not None else ""
    return value if re.fullmatch(pattern, value) else None


def year_of(value):
    try:
        value = int(str(value)[:4])
        return value if 1600 <= value <= 2200 else None
    except (ValueError, TypeError):
        return None


def record(provider, raw, meta, title, url, **fields):
    if not text(title):
        raise SourceError("missing_title")
    value = dict.fromkeys(
        [
            "year",
            "published_date",
            "journal_or_registry",
            "doi",
            "doi_original",
            "pmid",
            "pmcid",
            "nct_id",
            "abstract",
            "study_design",
            "results_available",
            "license",
            "access_level",
            "availability_checked_at",
            "study_id",
            "study_status",
            "phase",
            "enrollment",
            "eligibility_summary",
            "last_updated",
            "results_url",
        ]
    )
    value.update(
        record_type="article",
        title=text(title),
        authors=[],
        publication_type=[],
        conditions=[],
        interventions=[],
        outcomes=[],
        open_access_status="unknown",
        source_database=provider,
        source_record_url=url,
        retrieved_at=meta["retrieved_at"],
        origin=meta["origin"],
        raw_payload_hash=digest(raw),
        metadata_conflicts=[],
        study_links=[],
        integrity_status="unconfirmed",
        status_sources=[],
        evidence_type="publication_metadata",
        full_text_retrieved=False,
    )
    value.update(fields)
    for key in ("authors", "publication_type"):
        if not isinstance(value[key], list) or any(not isinstance(v, str) for v in value[key]):
            raise SourceError("malformed_record")
    value["doi_original"] = value["doi"]
    value["doi"] = normalize_doi(value["doi"])
    value["pmid"] = identifier(value["pmid"], r"\d+")
    value["pmcid"] = identifier(value["pmcid"], r"PMC\d+")
    value["nct_id"] = identifier(value["nct_id"], r"NCT\d{8}")
    value["year"] = year_of(value["year"])
    identity = next((value[k] for k in ("doi", "pmid", "pmcid", "nct_id") if value[k]), url)
    value["work_id"] = value["record_id"] = "WORK-" + digest(identity)[:20]
    value["access_level"] = "abstract" if value["abstract"] else "metadata"
    lowered = [p.lower() for p in value["publication_type"]]
    if "retracted publication" in lowered:
        value["integrity_status"] = "retracted"
    elif "retraction of publication" in lowered:
        value["integrity_status"] = "retraction_notice"
    elif "expression of concern" in lowered:
        value["integrity_status"] = "expression_of_concern"
    elif "published erratum" in lowered:
        value["integrity_status"] = "correction"
    if any("preprint" in p for p in lowered):
        value["evidence_type"] = "preprint"
    elif any("review" in p for p in lowered):
        value["evidence_type"] = "review"
    if value["integrity_status"] != "unconfirmed":
        value["status_sources"].append(
            {"provider": provider, "url": url, "status": value["integrity_status"], "at": now()}
        )
    supplied = [k for k, v in value.items() if v is not None and v != []]
    value["provenance"] = [
        {
            "provider": provider,
            "source_record_url": url,
            "retrieved_at": meta["retrieved_at"],
            "origin": meta["origin"],
            "raw_payload_hash": digest(raw),
            "fields": supplied,
        }
    ]
    return value


def europe_record(raw, meta):
    source, source_id = str(raw.get("source", "")), str(raw.get("id", ""))
    if not source or not source_id:
        raise SourceError("missing_source_id")
    return record(
        "europe_pmc",
        raw,
        meta,
        raw.get("title"),
        f"https://europepmc.org/article/{quote(source, safe='')}/{quote(source_id, safe='')}",
        doi=raw.get("doi"),
        pmid=raw.get("pmid"),
        pmcid=raw.get("pmcid"),
        authors=[text(a) for a in (raw.get("authorString") or "").split(", ") if text(a)],
        year=raw.get("pubYear"),
        published_date=raw.get("firstPublicationDate"),
        journal_or_registry=raw.get("journalInfo", {}).get("journal", {}).get("title"),
        abstract=text(raw.get("abstractText")),
        publication_type=(raw.get("pubTypeList") or {}).get("pubType", []),
        open_access_status={"Y": "open", "N": "closed"}.get(raw.get("isOpenAccess"), "unknown"),
    )


def xml_text(node):
    return text("".join(node.itertext())) if node is not None else None


def pubmed_records(body, meta):
    try:
        root = ET.fromstring(body)
    except Exception:
        raise SourceError("malformed_xml") from None
    if root.tag != "PubmedArticleSet":
        raise SourceError("malformed_response")
    output, excluded = [], []
    for article in root.findall("PubmedArticle"):
        pmid = xml_text(article.find("MedlineCitation/PMID"))
        ids = {
            n.get("IdType"): xml_text(n)
            for n in article.findall("PubmedData/ArticleIdList/ArticleId")
        }
        node = article.find("MedlineCitation/Article")
        if node is None:
            excluded.append({"provider": "pubmed", "source_id": pmid, "reason": "missing_article"})
            continue
        abstract = []
        for part in node.findall("Abstract/AbstractText"):
            label, content = part.get("Label"), xml_text(part)
            if content:
                abstract.append(f"{label}: {content}" if label else content)
        authors = []
        for author in node.findall("AuthorList/Author"):
            authors.append(
                xml_text(author.find("CollectiveName"))
                or " ".join(
                    filter(
                        None,
                        [
                            xml_text(author.find("LastName")),
                            xml_text(author.find("Initials")),
                        ],
                    )
                )
            )
        links = []
        for bank in node.findall("DataBankList/DataBank"):
            if xml_text(bank.find("DataBankName")) == "ClinicalTrials.gov":
                for item in bank.findall("AccessionNumberList/AccessionNumber"):
                    if nct := identifier(xml_text(item), r"NCT\d{8}"):
                        links.append(
                            {
                                "study_id": nct,
                                "relationship": "registered_study",
                                "provider": "pubmed",
                            }
                        )
        date = node.find("Journal/JournalIssue/PubDate")
        publication_year = xml_text(date.find("Year")) if date is not None else None
        if not publication_year and date is not None:
            publication_year = xml_text(date.find("MedlineDate"))
        try:
            output.append(
                record(
                    "pubmed",
                    {"xml": ET.tostring(article, encoding="unicode")},
                    meta,
                    xml_text(node.find("ArticleTitle")),
                    f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    pmid=pmid,
                    pmcid=ids.get("pmc"),
                    doi=ids.get("doi"),
                    year=publication_year,
                    authors=[a for a in authors if a],
                    abstract="\n".join(abstract) or None,
                    journal_or_registry=xml_text(node.find("Journal/Title")),
                    publication_type=[
                        content
                        for p in node.findall("PublicationTypeList/PublicationType")
                        if (content := xml_text(p))
                    ],
                    study_links=links,
                    study_id=links[0]["study_id"] if len(links) == 1 else None,
                )
            )
        except SourceError as error:
            excluded.append({"provider": "pubmed", "source_id": pmid, "reason": error.code})
    return output, excluded


def trial_record(raw, meta):
    protocol = raw["protocolSection"]
    identification = protocol["identificationModule"]
    nct = identifier(identification.get("nctId"), r"NCT\d{8}")
    if not nct:
        raise SourceError("missing_nct_id")
    status, design = protocol.get("statusModule", {}), protocol.get("designModule", {})
    interventions = protocol.get("armsInterventionsModule", {}).get("interventions", [])
    outcomes = protocol.get("outcomesModule", {})
    result_flag = raw.get("hasResults")
    has_results = (
        result_flag
        if isinstance(result_flag, bool)
        else (True if raw.get("resultsSection") else None)
    )
    return record(
        "clinical_trials",
        raw,
        meta,
        identification.get("briefTitle"),
        f"https://clinicaltrials.gov/study/{nct}",
        record_type="trial",
        nct_id=nct,
        study_id=nct,
        journal_or_registry="ClinicalTrials.gov",
        evidence_type="trial_registry",
        publication_type=["Trial registration"],
        study_status=status.get("overallStatus"),
        study_design=design.get("studyType"),
        phase=design.get("phases"),
        enrollment=design.get("enrollmentInfo"),
        conditions=protocol.get("conditionsModule", {}).get("conditions", []),
        interventions=[{"name": i.get("name"), "type": i.get("type")} for i in interventions],
        outcomes=[
            {"kind": kind, **item}
            for kind in ("primaryOutcomes", "secondaryOutcomes")
            for item in outcomes.get(kind, [])
        ],
        eligibility_summary=text(protocol.get("eligibilityModule", {}).get("eligibilityCriteria")),
        abstract=text(protocol.get("descriptionModule", {}).get("briefSummary")),
        published_date=status.get("studyFirstSubmitDate"),
        last_updated=status.get("lastUpdatePostDateStruct", {}).get("date"),
        results_available=has_results,
        results_url=f"https://clinicaltrials.gov/study/{nct}?tab=results" if has_results else None,
        start_date=status.get("startDateStruct"),
        completion_date=status.get("completionDateStruct"),
    )


def title_key(value):
    return " ".join(re.findall(r"\w+", (text(value) or "").casefold()))


def _versions_compatible(left, right):
    # A shared DOI does not collapse a protocol, preprint, correction or review into results.
    special = ("protocol", "preprint", "correction", "erratum", "retraction", "review")

    def kinds(value):
        words = " ".join(value["publication_type"]).lower()
        return {s for s in special if s in words}

    return left["record_type"] == right["record_type"] and kinds(left) == kinds(right)


def deduplicate(records):
    merged, links = [], []
    for candidate in records:
        match = None
        for current in merged:
            common = next(
                (
                    key
                    for key in ("doi", "pmid", "pmcid", "nct_id")
                    if current[key] and current[key] == candidate[key]
                ),
                None,
            )
            title_match = (
                title_key(current["title"]) == title_key(candidate["title"])
                and current["year"] is not None
                and current["year"] == candidate["year"]
                and current["authors"]
                and candidate["authors"]
                and title_key(current["authors"][0]) == title_key(candidate["authors"][0])
            )
            # Conflicting identifiers are never overridden by a title match.
            conflicting = any(
                current[k] and candidate[k] and current[k] != candidate[k]
                for k in ("doi", "pmid", "pmcid", "nct_id")
            )
            if common and (conflicting or not _versions_compatible(current, candidate)):
                links.append(
                    {
                        "from": candidate["source_record_url"],
                        "to": current["record_id"],
                        "relationship": "identifier_conflict_review",
                        "matched_by": common,
                    }
                )
                continue
            if common or (
                title_match and not conflicting and _versions_compatible(current, candidate)
            ):
                match = current
                links.append(
                    {
                        "from": candidate["source_record_url"],
                        "to": current["record_id"],
                        "relationship": "duplicate_metadata",
                        "matched_by": common or "title_year_author",
                    }
                )
                break
        if match is None:
            # Conflicting version records with the same primary ID need distinct work IDs.
            if any(r["record_id"] == candidate["record_id"] for r in merged):
                candidate["record_id"] += "-" + digest(candidate["source_record_url"])[:8]
                candidate["work_id"] = candidate["record_id"]
            merged.append(candidate)
            continue
        for key in ("title", "year", "doi", "pmid", "pmcid", "nct_id"):
            if (
                match[key] is not None
                and candidate[key] is not None
                and match[key] != candidate[key]
            ):
                match["metadata_conflicts"].append(
                    {
                        "field": key,
                        "values": [match[key], candidate[key]],
                        "provider": candidate["source_database"],
                    }
                )
        match["provenance"].extend(candidate["provenance"])
        match["status_sources"].extend(candidate["status_sources"])
        match["study_links"].extend(
            link for link in candidate["study_links"] if link not in match["study_links"]
        )
        if candidate["integrity_status"] != "unconfirmed":
            match["integrity_status"] = candidate["integrity_status"]
        for key, value in candidate.items():
            if match.get(key) is None or match.get(key) == []:
                match[key] = value
    for article in merged:
        for study in article["study_links"]:
            for trial in merged:
                if trial["record_type"] == "trial" and trial["nct_id"] == study["study_id"]:
                    links.append(
                        {
                            "from": article["record_id"],
                            "to": trial["record_id"],
                            "relationship": "report_of_registered_study",
                            "study_id": trial["nct_id"],
                        }
                    )
    return merged, links


def validate_citations(citations, run):
    eligible = {
        r["record_id"]
        for r in run["records"]
        if r["integrity_status"] not in ("retracted", "retraction_notice")
    }
    if not isinstance(citations, list) or any(
        not isinstance(c, str) or c not in eligible for c in citations
    ):
        raise SourceError("invalid_citation_id")
    return citations
