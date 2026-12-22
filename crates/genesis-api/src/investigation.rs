//! General research API and bounded, observation-driven agent execution.
use crate::{
    ApiError, ApiResult, App, gates, investigation_model as model, investigation_store::Record,
    investigation_tools as tools,
};
use anyhow::{Context, Result, ensure};
use axum::{
    Json,
    extract::{Path, State},
    http::{StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    fs,
    io::{Cursor, Write},
    path::PathBuf,
    process::Stdio,
    time::{Duration, Instant},
};
use tokio::{io::AsyncWriteExt, process::Command};
use uuid::Uuid;
use zip::{ZipWriter, write::SimpleFileOptions};

#[path = "investigation_team.rs"]
mod team;

fn conflict(e: anyhow::Error) -> ApiError {
    ApiError(StatusCode::CONFLICT, e.to_string())
}
pub(crate) fn load(app: &App, id: &str) -> ApiResult<Record> {
    Uuid::parse_str(id)
        .map_err(|_| ApiError(StatusCode::BAD_REQUEST, "Invalid investigation ID".into()))?;
    app.store
        .investigation(id)
        .map_err(conflict)?
        .ok_or(ApiError(
            StatusCode::NOT_FOUND,
            "Investigation not found".into(),
        ))
}
fn directory(app: &App, id: &str) -> PathBuf {
    app.root.join("runtime/investigations").join(id)
}
fn redact_source_fact_text(value: &mut Value) {
    match value {
        Value::Array(items) => items.iter_mut().for_each(redact_source_fact_text),
        Value::Object(fields) => {
            if fields.get("kind").and_then(Value::as_str) == Some("source_facts") {
                fields.remove("text");
            }
            fields.values_mut().for_each(redact_source_fact_text);
        }
        _ => {}
    }
}
fn safe_report_action_args(tool: &str, mut args: Value) -> Value {
    if matches!(tool, "write_report" | "write_report_section") {
        redact_source_fact_text(&mut args);
    }
    args
}
fn next_invalid_action_streak(current: u8, accepted: bool) -> u8 {
    if accepted {
        0
    } else {
        current.saturating_add(1)
    }
}
pub fn capabilities() -> Value {
    json!({"adapters":[
        {"id":"openaire","name":"OpenAIRE Graph","scope":"Multidisciplinary publication metadata","credentials":false},
        {"id":"doaj","name":"DOAJ","scope":"Open access journal articles and available abstracts","credentials":false},
        {"id":"datacite","name":"DataCite","scope":"Research dataset metadata and DOI links","credentials":false},
        {"id":"opencitations","name":"OpenCitations","scope":"Enter citations DOI or references DOI. Crossref supplies titles.","credentials":false},
        {"id":"biorxiv","name":"bioRxiv","scope":"Preprints from one feed page. Enter YYYY-MM-DD or recent keywords.","credentials":false},
        {"id":"medrxiv","name":"medRxiv","scope":"Medical preprints from one feed page. Enter YYYY-MM-DD or recent keywords.","credentials":false},
        {"id":"dblp","name":"DBLP","scope":"Computing publications. Automated access may be limited.","credentials":false},
        {"id":"biostudies","name":"BioStudies","scope":"Public study metadata and accession links","credentials":false},
        {"id":"crossref","name":"Crossref","scope":"General scholarly metadata; abstracts when supplied","credentials":false},
        {"id":"arxiv","name":"arXiv","scope":"Preprint metadata and abstracts; no PDF fetching","credentials":false},
        {"id":"europe_pmc","name":"Europe PMC","scope":"Biomedical metadata/abstracts; eligible licensed PMC paragraphs","credentials":false},
        {"id":"clinical_trials","name":"ClinicalTrials.gov","scope":"Trial registrations; registration is not an outcome","credentials":false}],
        "unavailable_adapters":["patents","dataset_download","arbitrary_web","pdf"],"starter_plan":"Editable template with keyword routing","cost":"Unknown","max_recoveries":3})
}
pub(crate) fn response(record: Record) -> Value {
    let checks: Value = record.state.sources.iter().filter_map(|s| s["record_id"].as_str()).map(|id|
        (id.to_string(), json!({"excluded":model::excluded(&record.state,id),"retracted":model::retracted(&record.state,id)}))).collect();
    let medical_check = record.state.medical_review.as_ref().map(|r| {
        let issue = crate::investigation_medical::validate_saved(&record.state, r)
            .err()
            .map(|e| e.to_string());
        json!({"current":issue.is_none(),"issue":issue})
    });
    json!({"progress":crate::investigation_activity::progress(&record.state),"medical_review_check":medical_check,"source_checks":checks,"coverage":model::coverage(&record.state),"citation_audit":model::audit(&record.state),"tools":tools::catalog(&record.state),"investigation":record})
}
pub async fn list(State(app): State<App>) -> ApiResult<Json<Value>> {
    let rows=app.store.investigations()?.into_iter().map(|r|json!({"id":r.id,"revision":r.revision,"topic":r.state.brief.topic,"status":r.state.status,"updated_at":r.updated_at,"sources":r.state.sources.len(),"llm_used":r.state.llm_used})).collect::<Vec<_>>();
    Ok(Json(
        json!({"investigations":rows,"capabilities":capabilities()}),
    ))
}
pub async fn create(
    State(app): State<App>,
    Json(brief): Json<model::Brief>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    let provider = crate::provider::settings();
    let state=model::new_state(brief,json!({"kind":"public_literature_investigation","data_source":"public_apis","model_configured":if provider.configured() {provider.model} else {None},"patient_uploads":false}))
        .map_err(|e|ApiError(StatusCode::UNPROCESSABLE_ENTITY,e.to_string()))?;
    let id = Uuid::new_v4().to_string();
    let record = app.store.create_investigation(&id, &state)?;
    Ok((StatusCode::CREATED, Json(response(record))))
}
pub async fn detail(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    Ok(Json(response(load(&app, &id)?)))
}
pub async fn history(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    load(&app, &id)?;
    let rows=app.store.investigation_history(&id).map_err(conflict)?.into_iter().map(|r|json!({"revision":r["revision"],"at":r["at"],"actor":r["actor"],"action":r["action"],"arguments":if r["action"]=="model_request" {json!({"context_saved_in_export":true})}else{r["arguments"].clone()},"observation":if r["action"]=="model_response" {json!({"decision":r["observation"]["decision"],"provider":r["observation"]["provider"],"validation_error":r["observation"]["validation_error"]})}else{r["observation"].clone()},"hash":r["hash"],"previous_hash":r["previous_hash"]})).collect::<Vec<_>>();
    Ok(Json(json!({"history":rows,"chain_verified":true})))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Action {
    revision: u64,
    tool: String,
    arguments: Value,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Start {
    revision: u64,
    #[serde(default)]
    parallel: Option<bool>,
}
fn within_budget(state: &model::State) -> Result<()> {
    let (u, b) = (&state.usage, &state.plan.budget);
    ensure!(u.actions < b.actions, "Action budget exhausted");
    ensure!(u.elapsed_seconds < b.seconds, "Time budget exhausted");
    ensure!(u.tokens < b.tokens, "Reported-token budget exhausted");
    Ok(())
}
fn active_action(state: &model::State) -> Result<()> {
    ensure!(
        state.status == "running" && !state.stop_requested,
        "Work was stopped before this action"
    );
    within_budget(state)
}
fn elapsed(app: &App, id: &str, started: Instant, base: u64) -> Result<()> {
    let value = base + started.elapsed().as_secs();
    // Fold accounting into a revision, including queue and failed-call time.
    app.store
        .edit_investigation(id, None, "system", "resource_checkpoint", json!({}), |s| {
            s.usage.elapsed_seconds = s.usage.elapsed_seconds.max(value);
            Ok(s.last_observation.clone())
        })?;
    Ok(())
}
fn boundary(app: &App, id: &str) -> Result<bool> {
    let row = app
        .store
        .investigation(id)?
        .context("Investigation missing")?;
    if row.state.status != "running" {
        return Ok(false);
    }
    let reason = if row.state.stop_requested {
        Some("Stopped by user; saved observations retained".to_string())
    } else {
        within_budget(&row.state).err().map(|e| e.to_string())
    };
    if let Some(reason) = reason {
        app.store
            .edit_investigation(id, None, "system", "stop_boundary", json!({}), |s| {
                s.status = if s.stop_requested {
                    "cancelled"
                } else {
                    "budget_exhausted"
                }
                .into();
                s.stop_reason = Some(reason.clone());
                Ok(json!({"reason":reason}))
            })?;
        return Ok(false);
    }
    Ok(true)
}
async fn worker(app: &App, id: &str, command: &str, input: &Value) -> Result<Value> {
    let state = app
        .store
        .investigation(id)?
        .context("Investigation missing")?
        .state;
    let seconds = state
        .plan
        .budget
        .seconds
        .saturating_sub(state.usage.elapsed_seconds)
        .clamp(1, 65);
    ensure!(
        state.status == "running" && !state.stop_requested,
        "Work was stopped before the request"
    );
    ensure!(
        state.usage.elapsed_seconds < state.plan.budget.seconds,
        "Time budget exhausted before request"
    );
    let dir = directory(app, id);
    fs::create_dir_all(&dir)?;
    let mut process = Command::new(app.root.join(".venv/bin/python"));
    process
        .arg("-m")
        .arg("genesis_science.cli")
        .arg(command)
        .arg("--directory")
        .arg(&dir)
        .current_dir(&*app.root)
        .env_remove("GENESIS_ACCESS_PASSWORD")
        .env_remove("GENESIS_DISCORD_WEBHOOK_URL")
        .kill_on_drop(true)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if command != "investigation-turn" {
        for key in [
            "GENESIS_LLM_API_KEY",
            "NVIDIA_API_KEY",
            "NCBI_CONTACT_EMAIL",
            "CROSSREF_CONTACT_EMAIL",
            "NCBI_API_KEY",
            "OPENALEX_API_KEY",
            "SEMANTIC_SCHOLAR_API_KEY",
        ] {
            process.env_remove(key);
        }
    }
    let mut child = process.spawn()?;
    child
        .stdin
        .take()
        .context("Missing tool input")?
        .write_all(&serde_json::to_vec(input)?)
        .await?;
    let output = tokio::select! {
        result = tokio::time::timeout(Duration::from_secs(seconds), child.wait_with_output()) => result.context("Bounded worker deadline exceeded")??,
        stopped = team::cancelled(app,id) => { stopped?; anyhow::bail!("Stopped by user") }
    };
    ensure!(
        output.stdout.len() < 12_000_000,
        "Worker response exceeds byte limit"
    );
    if !output.status.success() {
        let error: Value = serde_json::from_slice(&output.stderr).unwrap_or(
            json!({"code":"worker_failed","message":"Worker stopped without a structured result"}),
        );
        anyhow::bail!(
            "{}: {}",
            error["code"].as_str().unwrap_or("worker_failed"),
            error["message"].as_str().unwrap_or("Tool failed")
        );
    }
    let output: Value = serde_json::from_slice(&output.stdout)?;
    ensure!(output["ok"] == true, "Invalid worker envelope");
    Ok(output["result"].clone())
}
async fn network_worker(app: &App, id: &str, command: &str, input: &Value) -> Result<Value> {
    let row = app
        .store
        .investigation(id)?
        .context("Investigation missing")?;
    let started = Instant::now();
    let seconds = row
        .state
        .plan
        .budget
        .seconds
        .saturating_sub(row.state.usage.elapsed_seconds)
        .clamp(1, 10);
    static SEARCH_POOL: tokio::sync::Semaphore = tokio::sync::Semaphore::const_new(3);
    if command == "investigation-search" && row.state.team.is_some() {
        let _slot =
            tokio::time::timeout(Duration::from_secs(seconds), SEARCH_POOL.acquire()).await??;
        elapsed(app, id, started, row.state.usage.elapsed_seconds)?;
        return worker(app, id, command, input).await;
    }
    let permit = tokio::time::timeout(
        Duration::from_secs(seconds),
        app.literature_slots.clone().acquire_owned(),
    )
    .await;
    elapsed(app, id, started, row.state.usage.elapsed_seconds)?;
    let _permit = permit.context("Literature queue deadline exceeded")??;
    worker(app, id, command, input).await
}
fn denied(
    app: &App,
    id: &str,
    actor: &str,
    tool: &str,
    args: Value,
    error: &str,
) -> Result<Record> {
    let logged_args = safe_report_action_args(tool, args);
    app.store.edit_investigation(
        id,
        None,
        actor,
        "action_rejected",
        json!({"tool":tool,"arguments":logged_args}),
        |s| {
            s.usage.actions += 1;
            Ok(json!({"tool":tool,"accepted":false,"error":error}))
        },
    )
}
fn fallback(provider: &str, error: &str) -> Option<&'static str> {
    if !matches!(
        error,
        "timeout"
            | "http_429"
            | "http_503"
            | "http_502"
            | "http_504"
            | "http_202"
            | "local_rate_limit"
            | "network_error"
            | "job_deadline"
    ) {
        return None;
    }
    match provider {
        "dblp" | "crossref" | "arxiv" => Some("openaire"),
        "openaire" | "doaj" => Some("crossref"),
        "europe_pmc" => Some("doaj"),
        _ => None,
    }
}
async fn execute_action(app: &App, id: &str, actor: &str, tool: &str, args: Value) -> Result<()> {
    let row = app
        .store
        .investigation(id)?
        .context("Investigation missing")?;
    active_action(&row.state)?;
    if actor == "model" && tool == "spawn_readers" {
        return team::delegate(app, id, &row.state, args).await;
    }
    if tool == "search_branch" {
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Input {
            branch_id: String,
        }
        let input: Input = serde_json::from_value(args.clone())?;
        let mut branch = row
            .state
            .plan
            .branches
            .iter()
            .find(|b| b.id == input.branch_id)
            .context("Unknown saved branch")?
            .clone();
        let mut row = row;
        let started = Instant::now();
        let base = row.state.usage.elapsed_seconds;
        for attempt in 0..=1 {
            let actor = if attempt == 0 { actor } else { "system" };
            ensure!(
                row.state.usage.searches < row.state.plan.budget.searches,
                "Search budget exhausted; synthesize saved evidence or stop with gaps"
            );
            ensure!(
                !row.state
                    .searches
                    .iter()
                    .any(|r| r["provider"] == branch.provider
                        && r["query"]
                            .as_str()
                            .is_some_and(|q| q.trim().eq_ignore_ascii_case(branch.query.trim()))),
                "Identical query already attempted; revise a branch or use another source"
            );
            app.store.edit_investigation(
            id,
            None,
            actor,
            "search_reserved",
            json!({"tool":tool,"arguments":args,"branch":branch}),
            |s| {
                active_action(s)?;
                ensure!(s.usage.searches < s.plan.budget.searches, "Search budget exhausted");
                team::reserve_search(s,&branch)?;
                s.usage.actions += 1;
                s.usage.searches += 1;
                s.pending_operation = Some(
                    json!({"kind":"search","branch":branch,"at":chrono::Utc::now().to_rfc3339()}),
                );
                Ok(json!({"branch":branch,"attempt_consumed":true}))
            },
        )?;
            let input = json!({"provider":branch.provider,"query":branch.query});
            let result=network_worker(app,id,"investigation-search",&input).await.unwrap_or_else(|e|json!({"provider":branch.provider,"query":branch.query,"status":"unavailable","records":[],"normalized_sources":[],"untrusted_content":true,"error_code":e.to_string(),"searched_at":chrono::Utc::now().to_rfc3339(),"request_log":[],"call_counts":{}}));
            app.store
            .edit_investigation(id, None, "tool", "search_observation", input, |s| {
                let mut staged = s.clone();
                let observation = match model::merge_search(&mut staged, result.clone(), &branch) {
                    Ok(observation) => { *s = staged; observation },
                    Err(error) => {
                        let mut observation = model::merge_search(s, json!({"provider":branch.provider,"query":branch.query,"status":"unavailable","records":[],"untrusted_content":true,"error_code":format!("Search observation rejected: {error}"),"searched_at":chrono::Utc::now().to_rfc3339()}), &branch)?;
                        observation["rejected_untrusted_observation"] = result.clone();
                        observation
                    }
                };
                team::complete_search(s,&branch,&observation["search"]);
                Ok(observation)
            })?;
            if attempt == 1 || result["status"] != "unavailable" {
                break;
            }
            let Some(next) = fallback(
                &branch.provider,
                result["error_code"].as_str().unwrap_or(""),
            ) else {
                break;
            };
            elapsed(app, id, started, base)?;
            row = app
                .store
                .investigation(id)?
                .context("Investigation missing")?;
            let state = &row.state;
            if active_action(state).is_err()
                || state.usage.searches >= state.plan.budget.searches
                || state.searches.iter().any(|r| {
                    r["provider"] == next
                        && r["query"]
                            .as_str()
                            .is_some_and(|q| q.trim().eq_ignore_ascii_case(branch.query.trim()))
                })
            {
                break;
            }
            branch.provider = next.into();
        }
    } else if tool == "open_source" {
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Input {
            source_id: String,
        }
        let input: Input = serde_json::from_value(args.clone())?;
        let source = model::source(&row.state, &input.source_id)?.clone();
        ensure!(
            !model::excluded(&row.state, &input.source_id),
            "Source is excluded; restore it with a reason first"
        );
        if let Some(doc) = row
            .state
            .documents
            .iter()
            .find(|d| d["record_id"] == input.source_id)
        {
            let doc = doc.clone();
            app.store.edit_investigation(
                id,
                Some(row.revision),
                actor,
                "open_saved",
                args,
                |s| {
                    active_action(s)?;
                    s.usage.actions += 1;
                    Ok(json!({"document":doc,"new_network_call":false}))
                },
            )?;
            return Ok(());
        }
        ensure!(
            row.state.usage.opens < row.state.plan.budget.opens,
            "Document opening budget exhausted"
        );
        app.store.edit_investigation(
            id,
            Some(row.revision),
            actor,
            "open_reserved",
            args.clone(),
            |s| {
                active_action(s)?;
                s.usage.actions += 1;
                s.usage.opens += 1;
                s.pending_operation = Some(json!({"kind":"open","source_id":input.source_id,"at":chrono::Utc::now().to_rfc3339()}));
                Ok(json!({"source_id":input.source_id,"attempt_consumed":true}))
            },
        )?;
        let result = network_worker(app, id, "investigation-open", &source).await;
        app.store.edit_investigation(id,None,"tool","open_observation",args,|s| {
            s.pending_operation = None;
            match result {
                Ok(doc) if doc["record_id"]==input.source_id && doc["untrusted_content"]==true => {s.documents.push(doc.clone());Ok(json!({"document":doc}))},
                Ok(doc)=>Ok(json!({"error":"Opened source provenance mismatch","rejected_untrusted_observation":doc,"source_id":input.source_id,"full_text_retrieved":false})),
                Err(e)=>Ok(json!({"error":e.to_string(),"source_id":input.source_id,"full_text_retrieved":false})),
            }
        })?;
    } else {
        app.store.edit_investigation(
            id,
            Some(row.revision),
            actor,
            tool,
            safe_report_action_args(tool, args.clone()),
            |s| {
                active_action(s)?;
                if actor == "model" {
                    team::check_decision(s, tool, &args)?;
                }
                s.usage.actions += 1;
                model::apply(s, tool, args, actor)
            },
        )?;
    }
    Ok(())
}
async fn agent(app: &App, id: &str) -> Result<()> {
    let mut failures = 0;
    let clock = Instant::now();
    let clock_base = app
        .store
        .investigation(id)?
        .context("Investigation missing")?
        .state
        .usage
        .elapsed_seconds;
    loop {
        elapsed(app, id, clock, clock_base)?;
        if !boundary(app, id)? {
            break;
        }
        let row = app
            .store
            .investigation(id)?
            .context("Investigation missing")?;
        if row.state.usage.model_calls >= row.state.plan.budget.model_calls {
            app.store.edit_investigation(
                id,
                None,
                "system",
                "model_budget_exhausted",
                json!({}),
                |s| {
                    s.status = "budget_exhausted".into();
                    s.stop_reason = Some(
                        "Model-call budget exhausted; saved evidence and drafts retained".into(),
                    );
                    Ok(json!({"reason":s.stop_reason}))
                },
            )?;
            break;
        }
        if team::dispatch(app, id, &row).await? {
            continue;
        }
        let context = team::coordinator(&row.state);
        let reservation=app.store.edit_investigation(
            id,
            Some(row.revision),
            "system",
            "model_request",
            context.clone(),
            |s| {
                active_action(s)?;
                ensure!(
                    s.usage.model_calls < s.plan.budget.model_calls,
                    "Model-call budget exhausted"
                );
                s.usage.model_calls += 1;
                s.pending_operation = Some(json!({"kind":"model","role":context["workflow_guidance"]["research_role"],"agent":context["agent"],"at":chrono::Utc::now().to_rfc3339()}));
                Ok(json!({"request_reserved":true,"attempt_consumed":true}))
            },
        );
        if let Err(error) = reservation {
            let latest = app
                .store
                .investigation(id)?
                .context("Investigation missing")?;
            if latest.revision != row.revision {
                continue;
            }
            return Err(error);
        }
        let started = Instant::now();
        let base = row.state.usage.elapsed_seconds;
        let result = worker(app, id, "investigation-turn", &context).await;
        elapsed(app, id, started, base)?;
        let (decision, validation_error) = match result {
            Ok(result) => {
                let decision = result["decision"].clone();
                let validation_error = result["validation_error"].as_str().map(str::to_owned);
                let mut safe_result = result.clone();
                redact_source_fact_text(&mut safe_result);
                app.store.edit_investigation(
                    id,
                    None,
                    "model",
                    "model_response",
                    json!({}),
                    |s| {
                        s.llm_used = true;
                        s.pending_operation = None;
                        if let Some(n) = result["provider"]["tokens"].as_u64() {
                            s.usage.tokens += n
                        } else {
                            s.usage.unknown_usage += 1
                        }
                        Ok(safe_result)
                    },
                )?;
                (decision, validation_error)
            }
            Err(e) => {
                app.store.edit_investigation(
                    id,
                    None,
                    "system",
                    "model_failure",
                    json!({}),
                    |s| {
                        s.usage.unknown_usage += 1;
                        s.pending_operation = None;
                        Ok(json!({"error":e.to_string(),"offline_substitution":false}))
                    },
                )?;
                failures += 1;
                if failures >= 3 {
                    anyhow::bail!(
                        "Three consecutive provider failures; explicit recovery is required"
                    )
                }
                continue;
            }
        };
        if !boundary(app, id)? {
            break;
        }
        let tool = decision["tool"].as_str().unwrap_or("invalid_model_action");
        let args = decision["arguments"].clone();
        let started = Instant::now();
        let base = app
            .store
            .investigation(id)?
            .context("Investigation missing")?
            .state
            .usage
            .elapsed_seconds;
        let current = app
            .store
            .investigation(id)?
            .context("Investigation missing")?;
        if team::superseded(&row.state, &current.state) {
            continue;
        }
        let outcome = match validation_error.map_or_else(
            || team::check_decision(&current.state, tool, &args),
            |error| Err(anyhow::anyhow!(error)),
        ) {
            Ok(()) => execute_action(app, id, "model", tool, args.clone()).await,
            Err(e) => Err(e),
        };
        if let Err(e) = outcome {
            denied(app, id, "model", tool, args, &e.to_string())?;
            failures = next_invalid_action_streak(failures, false);
            if failures >= 3 {
                anyhow::bail!(
                    "Three consecutive invalid actions; revise the plan or evidence before recovery"
                )
            }
        } else {
            failures = next_invalid_action_streak(failures, true);
            team::acknowledge(app, id, &row.state, tool, &args, &decision["summary"])?;
        }
        // Keep the actual tool observation in last_observation; account time separately below.
        let value = base + started.elapsed().as_secs();
        app.store
            .edit_investigation(id, None, "system", "action_checkpoint", json!({}), |s| {
                s.usage.elapsed_seconds = s.usage.elapsed_seconds.max(value);
                Ok(s.last_observation.clone())
            })?;
    }
    Ok(())
}
async fn launch(
    app: App,
    id: String,
    action: Option<Action>,
    permit: tokio::sync::OwnedSemaphorePermit,
) {
    let _permit = permit;
    let started = Instant::now();
    let base = app
        .store
        .investigation(&id)
        .ok()
        .flatten()
        .map(|r| r.state.usage.elapsed_seconds)
        .unwrap_or(0);
    let result = if let Some(input) = action {
        match execute_action(&app, &id, "user", &input.tool, input.arguments.clone()).await {
            Ok(()) => Ok(()),
            Err(e) => {
                let _ = denied(
                    &app,
                    &id,
                    "user",
                    &input.tool,
                    input.arguments,
                    &e.to_string(),
                );
                Err(e)
            }
        }
    } else {
        agent(&app, &id).await
    };
    let _ = elapsed(&app, &id, started, base);
    let _ = app
        .store
        .edit_investigation(&id, None, "system", "execution_end", json!({}), |s| {
            if s.status == "running" {
                let budget_error = within_budget(s).err().map(|e| e.to_string());
                s.status = if s.stop_requested {
                    "cancelled"
                } else if budget_error.is_some() {
                    "budget_exhausted"
                } else if result.is_err() {
                    "failed"
                } else {
                    "ready"
                }
                .into();
                s.stop_reason = if s.stop_requested {
                    Some("Stopped by user at the tool boundary".into())
                } else {
                    budget_error.or_else(|| result.as_ref().err().map(ToString::to_string))
                };
            }
            Ok(json!({"status":s.status,"reason":s.stop_reason,"saved_observations_retained":true}))
        });
}
pub async fn action(
    State(app): State<App>,
    Path(id): Path<String>,
    Json(input): Json<Action>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    let row = load(&app, &id)?;
    if row.revision != input.revision || row.state.status == "running" {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Reload the latest revision; stop running work before editing".into(),
        ));
    }
    if ["search_branch", "open_source"].contains(&input.tool.as_str()) {
        if !["ready", "paused", "completed"].contains(&row.state.status.as_str()) {
            return Err(ApiError(
                StatusCode::CONFLICT,
                "Recover this stopped job before running another tool".into(),
            ));
        }
        within_budget(&row.state).map_err(conflict)?;
        let permit = app.slots.clone().try_acquire_owned().map_err(|_| {
            ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "Two jobs are already running".into(),
            )
        })?;
        let row = app
            .store
            .edit_investigation(
                &id,
                Some(input.revision),
                "user",
                "manual_start",
                json!({"tool":input.tool,"arguments":input.arguments}),
                |s| {
                    s.status = "running".into();
                    s.stop_requested = false;
                    s.stop_reason = None;
                    Ok(json!({"mode":"manual","llm_used_for_action":false}))
                },
            )
            .map_err(conflict)?;
        tokio::spawn(launch(app, id, Some(input), permit));
        Ok((StatusCode::ACCEPTED, Json(response(row))))
    } else {
        let result = app.store.edit_investigation(
            &id,
            Some(input.revision),
            "user",
            &input.tool,
            input.arguments.clone(),
            |s| {
                if s.status == "completed" {
                    s.status = "ready".into();
                    s.stop_reason = Some(
                        "Edited after completion; current report is a draft until revalidated"
                            .into(),
                    );
                }
                model::apply(s, &input.tool, input.arguments.clone(), "user")
            },
        );
        match result {
            Ok(row) => Ok((StatusCode::OK, Json(response(row)))),
            Err(e) => {
                denied(
                    &app,
                    &id,
                    "user",
                    &input.tool,
                    input.arguments,
                    &e.to_string(),
                )?;
                Err(conflict(e))
            }
        }
    }
}
pub async fn start(
    State(app): State<App>,
    Path(id): Path<String>,
    Json(input): Json<Start>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    let row = load(&app, &id)?;
    if row.revision != input.revision || !["ready", "paused"].contains(&row.state.status.as_str()) {
        return Err(ApiError(StatusCode::CONFLICT,"Start needs the latest ready/paused revision; use recovery after failure or cancellation".into()));
    }
    if !crate::provider::settings().configured() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Configure a model to use AI, or run branches and edit artifacts manually".into(),
        ));
    }
    within_budget(&row.state).map_err(conflict)?;
    let permit = app.slots.clone().try_acquire_owned().map_err(|_| {
        ApiError(
            StatusCode::TOO_MANY_REQUESTS,
            "Two jobs are already running".into(),
        )
    })?;
    let row=app.store.edit_investigation(&id,Some(input.revision),"user","agent_start",json!({}),|s|{
        if input.parallel.unwrap_or(true) {s.team.get_or_insert_with(Default::default);}
        s.status="running".into();s.stop_requested=false;s.stop_reason=None;Ok(json!({"mode":"model_directed","parallel":s.team.is_some(),"plan_revision":input.revision,"budget":s.plan.budget}))}).map_err(conflict)?;
    tokio::spawn(launch(app, id, None, permit));
    Ok((StatusCode::ACCEPTED, Json(response(row))))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Direction {
    message: String,
}
pub async fn steer(
    State(app): State<App>,
    Path(id): Path<String>,
    Json(input): Json<Direction>,
) -> ApiResult<Json<Value>> {
    load(&app, &id)?;
    let message = input.message.trim();
    let row = app
        .store
        .edit_investigation(
            &id,
            None,
            "user",
            "main_command",
            json!({"message":message}),
            |s| {
                model::text(message, 3, 1200)?;
                model::public_input(message)?;
                ensure!(
                    ["ready", "paused", "running"].contains(&s.status.as_str())
                        && !s.stop_requested,
                    "No active or ready investigation"
                );
                ensure!(
                    s.status != "running" || s.team.is_some(),
                    "Manual operation in progress"
                );
                let t = s.team.get_or_insert_with(Default::default);
                ensure!(
                    t.commands.len() < 100 && t.commands.len() - t.handled < 4,
                    "Command queue full"
                );
                t.commands.push(message.into());
                Ok(json!({"queued":t.commands.len()}))
            },
        )
        .map_err(conflict)?;
    Ok(Json(response(row)))
}
pub async fn stop(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    load(&app, &id)?;
    let row=app.store.edit_investigation(&id,None,"user","stop_requested",json!({}),|s|{ensure!(s.status=="running","No active work to stop");s.stop_requested=true;Ok(json!({"stop_requested":true,"notice":"An in-flight bounded call may finish; next action is cancelled"}))}).map_err(conflict)?;
    Ok(Json(response(row)))
}
pub async fn recover(
    State(app): State<App>,
    Path(id): Path<String>,
    Json(input): Json<Start>,
) -> ApiResult<Json<Value>> {
    load(&app, &id)?;
    let row=app.store.edit_investigation(&id,Some(input.revision),"user","recover",json!({}),|s|{
        ensure!(["failed","interrupted","cancelled","budget_exhausted"].contains(&s.status.as_str()),"Recovery requires a stopped or interrupted job");
        ensure!(s.usage.recoveries<3,"Three recovery limit reached; export the partial evidence");
        within_budget(s)?;ensure!(s.usage.model_calls<s.plan.budget.model_calls,"Increase the reviewed model-call budget before recovery");
        s.usage.recoveries+=1;s.status="ready".into();s.stop_requested=false;s.stop_reason=Some("Recovered explicitly; consumed attempts and saved sources retained. No work started yet.".into());
        Ok(json!({"recoveries":s.usage.recoveries,"automatic_retry":false,"sources_retained":s.sources.len()}))
    }).map_err(conflict)?;
    Ok(Json(response(row)))
}
pub fn export_files(app: &App, id: &str) -> Result<Vec<(String, Vec<u8>)>> {
    let history = app.store.investigation_history(id)?;
    let last = history.last().context("Empty research ledger")?;
    let state: model::State = serde_json::from_value(last["state"].clone())?;
    ensure!(
        state.status != "running",
        "Stop active work before exporting a consistent snapshot"
    );
    let mut files: Vec<(String, Vec<u8>)> = vec![];
    let values = [
        (
            "investigation.json",
            json!({"id":id,"revision":last["revision"],"head_hash":last["hash"],"state":state}),
        ),
        ("plan.json", json!(state.plan)),
        ("queries.json", json!(state.searches)),
        ("coverage.json", model::coverage(&state)),
        ("sources.json", json!(state.sources)),
        ("documents.json", json!(state.documents)),
        ("evidence_map.json", json!(state.evidence)),
        ("exclusions.json", json!(state.exclusions)),
        ("ideas.json", json!(state.ideas)),
        ("report.json", json!(state.report)),
        ("citation_audit.json", model::audit(&state)),
        ("resource_use.json", json!(state.usage)),
        ("action_history.json", json!(history)),
    ];
    for (name, value) in values {
        files.push((name.into(), serde_json::to_vec_pretty(&value)?));
    }
    if state.brief.research_mode == "medical" {
        files.push((
            "medical_review.json".into(),
            serde_json::to_vec_pretty(&state.medical_review)?,
        ));
    }
    let report = match model::report_markdown(&state) {
        Ok(r) => r,
        Err(e) => format!(
            "# Incomplete research draft\n\nNo currently valid report is available: {e}\n\nThe bundle retains all drafts, citation audit issues, evidence, gaps and action history. Status: {}. Reason: {}\n",
            state.status,
            state.stop_reason.as_deref().unwrap_or("No report written")
        ),
    };
    files.push(("report.md".into(), report.into_bytes()));
    let inventory: Value = files
        .iter()
        .map(|(n, b)| (n.clone(), json!(gates::hash(b))))
        .collect();
    files.push((
        "checksums.json".into(),
        serde_json::to_vec_pretty(&inventory)?,
    ));
    Ok(files)
}
pub async fn bundle(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Response> {
    load(&app, &id)?;
    let files = export_files(&app, &id).map_err(conflict)?;
    let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
    for (name, bytes) in files {
        zip.start_file(
            name,
            SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated),
        )?;
        zip.write_all(&bytes)?;
    }
    Ok((
        [
            (header::CONTENT_TYPE, "application/zip".to_string()),
            (
                header::CONTENT_DISPOSITION,
                format!("attachment; filename=genesis-research-{id}.zip"),
            ),
        ],
        zip.finish()?.into_inner(),
    )
        .into_response())
}
pub async fn report(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Response> {
    let row = load(&app, &id)?;
    app.store.investigation_history(&id).map_err(conflict)?;
    let report = model::report_markdown(&row.state).map_err(conflict)?;
    if row.state.status == "running" {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Stop active work before downloading a consistent report".into(),
        ));
    }
    Ok((
        [
            (header::CONTENT_TYPE, "text/markdown; charset=utf-8"),
            (
                header::CONTENT_DISPOSITION,
                "attachment; filename=research-report.md",
            ),
        ],
        report,
    )
        .into_response())
}

#[cfg(test)]
mod reporter_safety_tests {
    use super::*;

    #[test]
    fn rejected_report_arguments_never_persist_source_quote_text() {
        let args = json!({"title":"Draft","index":0,"section":{
            "kind":"source_facts","citations":["E1"],"text":"private quote Ω"
        }});
        let logged = safe_report_action_args("write_report_section", args);
        assert!(logged["section"].get("text").is_none());
        assert!(!logged.to_string().contains("private quote Ω"));
    }

    #[test]
    fn model_response_history_redacts_source_fact_quotes_recursively() {
        let mut response = json!({"decision":{"tool":"write_report_section","arguments":{
            "section":{"kind":"source_facts","citations":["E1"],"text":"secret quote"}
        }}});
        redact_source_fact_text(&mut response);
        assert!(!response.to_string().contains("secret quote"));
        assert_eq!(
            response["decision"]["arguments"]["section"]["citations"][0],
            "E1"
        );
    }

    #[test]
    fn invalid_action_streak_stops_at_three_and_success_resets_it() {
        let streak = next_invalid_action_streak(0, false);
        let streak = next_invalid_action_streak(streak, false);
        let streak = next_invalid_action_streak(streak, false);
        assert_eq!(streak, 3);
        assert_eq!(next_invalid_action_streak(streak, true), 0);
    }
}
