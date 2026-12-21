//! Bounded public literature tools. Only returned record IDs can select an article.
use crate::{App, literature, worker};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::path::Path;

const SEARCHES: usize = 2;
const PAPERS: usize = 4;

fn slots(chat: bool, kind: &str) -> Vec<String> {
    let prefix = if chat { "chat" } else { "research" };
    (1..=if kind == "search" { SEARCHES } else { PAPERS })
        .map(|i| format!("{prefix}_{kind}_{i}.json"))
        .collect()
}
pub fn names(dir: &Path) -> Vec<String> {
    [false, true]
        .into_iter()
        .flat_map(|chat| {
            ["search", "paper"]
                .into_iter()
                .flat_map(move |kind| slots(chat, kind))
        })
        .filter(|name| dir.join(name).is_file())
        .collect()
}
pub fn is_key(name: &str) -> bool {
    [false, true].into_iter().any(|chat| {
        ["search", "paper"]
            .into_iter()
            .any(|kind| slots(chat, kind).iter().any(|n| n == name))
    })
}
pub fn tools(dir: &Path, chat: bool) -> Vec<Value> {
    let ready = slots(chat, "search").iter().any(|n| !dir.join(n).exists());
    vec![
        json!({"name":"search_literature","purpose":"Search public Europe PMC articles and ClinicalTrials.gov registrations; check shortlisted DOIs with Crossref. No login, key or contact email. Returns source record IDs. Two searches per investigation/question, at most 8 HTTP calls each; literature cannot alter the frozen science protocol.",
            "arguments_schema":{"type":"object","required":["condition"],"properties":{"condition":{"type":"string","minLength":2,"maxLength":160},"intervention":{"type":"string","maxLength":160},"evidence_type":{"enum":["all","systematic_review","clinical_trial"]}},"additionalProperties":false},
            "ready":ready,"why_not_ready":if ready{Value::Null}else{json!("Two public search attempts have been used.")}}),
        json!({"name":"open_paper","purpose":"Read a returned record_id. Retrieves licensed Europe PMC full text where available; otherwise returns the actual abstract, metadata or registry entry. Four new documents per investigation/question, at most 3 HTTP calls each. offset pages through saved text without another HTTP request. Cite the artifact, record ID and paragraph locator; do not invent unread content.",
            "arguments_schema":{"type":"object","required":["record_id"],"properties":{"record_id":{"type":"string","pattern":"^WORK-[a-f0-9]{20}$"},"offset":{"type":"integer","minimum":0,"maximum":180000}},"additionalProperties":false},"ready":true,"why_not_ready":null}),
    ]
}
pub fn validate(name: &str, args: &Value) -> Result<()> {
    let object = args
        .as_object()
        .context("Research arguments must be an object")?;
    if name == "search_literature" {
        ensure!(
            object
                .keys()
                .all(|k| ["condition", "intervention", "evidence_type"].contains(&k.as_str())),
            "Unknown research query field"
        );
        for key in ["condition", "intervention"] {
            if key == "intervention" && !object.contains_key(key) {
                continue;
            }
            let value = args[key]
                .as_str()
                .context("Research concepts must be text")?;
            let min = if key == "condition" { 2 } else { 0 };
            ensure!(
                (min..=160).contains(&value.trim().chars().count())
                    && !value.chars().any(char::is_control)
                    && !value.contains('@'),
                "Invalid public research concept"
            );
            crate::agent::check_user_message(if value.is_empty() {
                "empty optional concept"
            } else {
                value
            })?;
        }
        ensure!(
            args.get("evidence_type")
                .is_none_or(|v| v.as_str().is_some_and(|s| [
                    "all",
                    "systematic_review",
                    "clinical_trial"
                ]
                .contains(&s))),
            "Invalid evidence filter"
        );
    } else {
        ensure!(
            name == "open_paper"
                && object
                    .keys()
                    .all(|k| ["record_id", "offset"].contains(&k.as_str())),
            "Unknown paper field"
        );
        let id = args["record_id"].as_str().context("Missing record ID")?;
        ensure!(
            id.len() == 25
                && id.starts_with("WORK-")
                && id[5..]
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)),
            "Open only a returned WORK record ID, not a URL or path"
        );
        ensure!(
            args.get("offset")
                .is_none_or(|v| v.as_u64().is_some_and(|n| n <= 180_000)),
            "Invalid paper offset"
        );
    }
    Ok(())
}
fn available_slot(dir: &Path, chat: bool, kind: &str) -> Result<String> {
    slots(chat, kind)
        .into_iter()
        .find(|n| !dir.join(n).exists())
        .context("Public research tool budget exhausted")
}
fn source_record(dir: &Path, id: &str) -> Result<Value> {
    for name in names(dir).into_iter().filter(|n| n.contains("_search_")) {
        let result = worker::read(&dir.join(name))?;
        if let Some(record) = result["records"]
            .as_array()
            .and_then(|records| records.iter().find(|r| r["record_id"] == id))
        {
            return Ok(record.clone());
        }
    }
    anyhow::bail!("Record ID was not returned by a search in this investigation/question")
}
pub fn view(name: &str, value: &Value, offset: usize) -> Result<Value> {
    if value.get("records").is_none() && value["status"] == "unavailable" {
        let mut result = value.clone();
        result["artifact"] = json!(name);
        return Ok(result);
    }
    if name.contains("_search_") {
        return Ok(
            json!({"artifact":name,"status":value["status"],"query_plan":value["query_plan"],"searched_at":value["searched_at"],"providers":value["providers"],"limitations":value["limitations"],"omitted_providers":value["omitted_providers"],"call_counts":value["call_counts"],"untrusted_content":true,
            "records":value["records"].as_array().map(|records| records.iter().map(|r| json!({"record_id":r["record_id"],"title":r["title"],"year":r["year"],"doi":r["doi"],"pmcid":r["pmcid"],"record_type":r["record_type"],"publication_type":r["publication_type"],"integrity_status":r["integrity_status"],"access_level":r["access_level"],"open_access_status":r["open_access_status"],"source_record_url":r["source_record_url"]})).collect::<Vec<_>>())}),
        );
    }
    let mut result = value.clone();
    let passages = value["passages"].as_array().cloned().unwrap_or_default();
    let total: usize = passages
        .iter()
        .filter_map(|p| p["text"].as_str())
        .map(|s| s.chars().count())
        .sum();
    ensure!(offset <= total, "Paper offset is past the saved text");
    let end = offset.saturating_add(6000).min(total);
    let mut start = 0;
    let mut page = vec![];
    for mut passage in passages {
        let text = passage["text"].as_str().unwrap_or_default();
        let length = text.chars().count();
        if start < end && start + length > offset {
            passage["text"] = json!(
                text.chars()
                    .skip(offset.saturating_sub(start))
                    .take(end.saturating_sub(start).min(length) - offset.saturating_sub(start))
                    .collect::<String>()
            );
            page.push(passage);
        }
        start += length;
    }
    result["artifact"] = json!(name);
    result["passages"] = json!(page);
    result["offset"] = json!(offset);
    result["total_characters"] = json!(total);
    result["next_offset"] = if end < total { json!(end) } else { Value::Null };
    Ok(result)
}
pub async fn execute(app: &App, dir: &Path, name: &str, args: &Value, chat: bool) -> Result<Value> {
    validate(name, args)?;
    let code = worker::read(&dir.join("code_snapshot.json"))?;
    for (name, source) in code.as_object().context("Missing source snapshot")? {
        crate::gates::verify_file(
            &app.root.join(name),
            source["sha256"].as_str().context("Missing source hash")?,
        )?;
    }
    let offset = args["offset"].as_u64().unwrap_or(0) as usize;
    let (artifact, command, input) = if name == "search_literature" {
        (
            available_slot(dir, chat, "search")?,
            "research-search",
            args.clone(),
        )
    } else {
        let id = args["record_id"].as_str().context("Missing paper ID")?;
        for artifact in names(dir).into_iter().filter(|n| n.contains("_paper_")) {
            let paper = worker::read(&dir.join(&artifact))?;
            if paper["record_id"] == id && paper["passages"].is_array() {
                return view(&artifact, &paper, offset);
            }
        }
        ensure!(
            offset == 0,
            "Open a new paper at offset 0, then use its returned next_offset"
        );
        let record = source_record(dir, id)?;
        (available_slot(dir, chat, "paper")?, "research-open", record)
    };
    // A failed or interrupted attempt consumes its slot; no endless retries via new calls.
    worker::save(
        &dir.join(&artifact),
        &json!({"status":"unavailable","tool":name,"arguments":args,"error":"Attempt did not produce a verified result"}),
    )?;
    let _permit = tokio::time::timeout(
        std::time::Duration::from_secs(70),
        app.literature_slots.acquire(),
    )
    .await
    .context("Public research queue deadline exceeded")??;
    match literature::worker(app, command, dir, Some(&input)).await {
        Ok(value) => {
            ensure!(
                value["untrusted_content"] == true,
                "Missing source trust boundary"
            );
            worker::save(&dir.join(&artifact), &value)?;
            view(&artifact, &value, offset)
        }
        Err(_) => Ok(
            json!({"artifact":artifact,"status":"unavailable","error":"Public research request failed. The attempt is retained and science permissions are unchanged."}),
        ),
    }
}
pub fn artifacts(dir: &Path) -> Result<Value> {
    names(dir)
        .into_iter()
        .map(|name| Ok((name.clone(), worker::read(&dir.join(name))?)))
        .collect()
}
pub fn validate_citations(dir: &Path, decision: &Value) -> Result<()> {
    let summary = decision["summary"].as_str().unwrap_or_default();
    for (start, _) in summary.match_indices("WORK-") {
        let id = summary
            .get(start..start + 25)
            .context("Incomplete research citation ID")?;
        validate("open_paper", &json!({"record_id":id}))?;
        let refs = decision["evidence_ids"]
            .as_array()
            .context("Missing evidence references")?;
        let mut found = false;
        for name in refs.iter().filter_map(Value::as_str).filter(|n| is_key(n)) {
            let value = worker::read(&dir.join(name))?;
            found |= value["record_id"] == id
                || value["records"]
                    .as_array()
                    .is_some_and(|records| records.iter().any(|r| r["record_id"] == id));
        }
        ensure!(
            found,
            "Research citation ID must belong to a referenced research artifact"
        );
    }
    Ok(())
}
pub fn sources(dir: &Path) -> Result<Vec<Value>> {
    let mut output = vec![];
    for name in names(dir).into_iter().filter(|n| n.contains("_paper_")) {
        let value = worker::read(&dir.join(&name))?;
        if value["record_id"].is_string() {
            output.push(json!({"artifact":name,"record_id":value["record_id"],"title":value["title"],"url":value["source_record_url"],"access_level":value["access_level"],"license":value["license"],"full_text_status":value["full_text_status"]}));
        }
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn inputs_cannot_choose_urls_paths_credentials_or_private_records() {
        for args in [
            json!({"record_id":"http://localhost"}),
            json!({"record_id":"../holdout.json"}),
            json!({"record_id":"WORK-aaaaaaaaaaaaaaaaaaaa","offset":-1}),
            json!({"record_id":"WORK-aaaaaaaaaaaaaaaaaaaa","offset":true}),
        ] {
            assert!(validate("open_paper", &args).is_err());
        }
        for args in [
            json!({"condition":"asthma","url":"https://example.org"}),
            json!({"condition":"asthma","mailto":"a@b.org"}),
            json!({"condition":"patient record"}),
            json!({"condition":"a@b.org"}),
        ] {
            assert!(validate("search_literature", &args).is_err());
        }
        assert!(
            validate(
                "search_literature",
                &json!({"condition":"asthma","evidence_type":"all"})
            )
            .is_ok()
        );
    }
    #[test]
    fn budgets_and_record_membership_are_separate_for_questions() {
        let root = tempfile::tempdir().unwrap();
        assert!(source_record(root.path(), "WORK-aaaaaaaaaaaaaaaaaaaa").is_err());
        for name in slots(false, "search") {
            worker::save(&root.path().join(name), &json!({"status":"unavailable"})).unwrap();
        }
        assert!(available_slot(root.path(), false, "search").is_err());
        assert_eq!(
            available_slot(root.path(), true, "search").unwrap(),
            "chat_search_1.json"
        );
        assert!(!is_key("../research_search_1.json"));
        assert!(!is_key("research_search_3.json"));
    }
    #[test]
    fn paper_paging_preserves_unicode_locators_and_saved_content() {
        let value = json!({"passages":[{"locator":"body/p1","text":"ก".repeat(6500)},{"locator":"body/p2","text":"อ่านจบ"}]});
        let first = view("research_paper_1.json", &value, 0).unwrap();
        assert_eq!(first["next_offset"], 6000);
        assert_eq!(
            first["passages"][0]["text"]
                .as_str()
                .unwrap()
                .chars()
                .count(),
            6000
        );
        let next = view("research_paper_1.json", &value, 6000).unwrap();
        assert_eq!(next["passages"][0]["locator"], "body/p1");
        assert_eq!(next["passages"][1]["text"], "อ่านจบ");
        assert!(next["next_offset"].is_null());
        assert!(view("research_paper_1.json", &value, 7000).is_err());
        assert_eq!(
            value["passages"][0]["text"]
                .as_str()
                .unwrap()
                .chars()
                .count(),
            6500
        );
    }
    #[test]
    fn invented_work_citations_are_rejected_even_with_a_real_artifact_key() {
        let root = tempfile::tempdir().unwrap();
        worker::save(
            &root.path().join("research_search_1.json"),
            &json!({"records":[{"record_id":"WORK-aaaaaaaaaaaaaaaaaaaa"}]}),
        )
        .unwrap();
        let mut decision = json!({"summary":"Read WORK-aaaaaaaaaaaaaaaaaaaa", "evidence_ids":["research_search_1.json"]});
        assert!(validate_citations(root.path(), &decision).is_ok());
        decision["summary"] = json!("Read WORK-bbbbbbbbbbbbbbbbbbbb");
        assert!(validate_citations(root.path(), &decision).is_err());
    }
}
