//! Model-selected planner and worker actions; Rust owns every execution boundary.
use crate::{App, gates, research, worker};
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
    time::{Duration, Instant},
};
use uuid::Uuid;

const PLANNER_TURNS: usize = 18;
const WORKER_TURNS: usize = 10;
const WORKER_SLICE: usize = 4;
const MODEL_CALLS: usize = 48;
const TOKEN_BUDGET: u64 = 240_000;
const ELAPSED: Duration = Duration::from_secs(900);
const KINDS: [&str; 5] = ["data", "analysis", "critic", "replication", "verification"];
const EVIDENCE: &[&str] = &[
    "plan.json",
    "planning.json",
    "manifest.json",
    "qc.json",
    "discovery.json",
    "review.json",
    "registry.json",
    "replication.json",
    "verification.json",
    "environment.json",
    "references.json",
    "gene_sets.json",
    "agent_readiness.json",
];

pub fn limits() -> Value {
    json!({"planner_turns":PLANNER_TURNS,"worker_turns":WORKER_TURNS,"worker_sessions":5,
        "worker_turns_per_planner_boundary":WORKER_SLICE,"model_calls":MODEL_CALLS,
        "reported_tokens":TOKEN_BUDGET,"elapsed_seconds":ELAPSED.as_secs(),
        "unknown_usage":"Calls remain bounded when the provider omits usage; unknown tokens are not counted as zero."})
}

#[derive(Clone, Serialize, Deserialize)]
struct Session {
    id: String,
    role: String,
    kind: Option<String>,
    task: String,
    status: String,
    turns: usize,
    plan: Vec<Value>,
    history: Vec<Value>,
    last_observation: Value,
    result: Option<Value>,
    repeated_action: String,
    repeats: usize,
    invalid_actions: usize,
}
impl Session {
    fn new(id: String, role: &str, kind: Option<String>, task: String) -> Self {
        Self {
            id,
            role: role.into(),
            kind,
            task,
            status: "working".into(),
            turns: 0,
            plan: vec![],
            history: vec![],
            last_observation: json!({"message":"No action has executed in this session yet."}),
            result: None,
            repeated_action: String::new(),
            repeats: 0,
            invalid_actions: 0,
        }
    }
}

#[derive(Clone, Serialize)]
struct AgentState {
    schema_version: u32,
    started_at: String,
    model: String,
    planner: Session,
    workers: Vec<Session>,
    provider_calls: usize,
    provider_tokens: u64,
    unreported_usage_calls: usize,
    consecutive_provider_errors: usize,
    tool_actions: usize,
    steering_delivered: usize,
    steering: Vec<Value>,
    artifact_hashes: BTreeMap<String, String>,
    #[serde(skip)]
    trace: Vec<Value>,
}
impl AgentState {
    fn new(model: String) -> Self {
        Self {schema_version:1,started_at:timestamp(),model,
            planner:Session::new("planner-1".into(),"planner",None,"Investigate the approved synthetic research question; delegate, observe, revise and verify.".into()),
            workers:vec![],provider_calls:0,provider_tokens:0,unreported_usage_calls:0,
            consecutive_provider_errors:0,tool_actions:0,steering_delivered:0,steering:vec![],
            artifact_hashes:BTreeMap::new(),trace:vec![]}
    }
    fn session(&self, index: Option<usize>) -> &Session {
        index.map_or(&self.planner, |i| &self.workers[i])
    }
    fn session_mut(&mut self, index: Option<usize>) -> &mut Session {
        index.map_or(&mut self.planner, |i| &mut self.workers[i])
    }
}

fn timestamp() -> String {
    chrono::Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Millis, true)
}
fn directory(app: &App, id: &str) -> PathBuf {
    app.root.join("runtime/runs").join(id)
}
fn save_state(app: &App, id: &str, state: &AgentState) -> Result<()> {
    let dir = directory(app, id);
    worker::save(
        &dir.join("agent_trace.json"),
        &json!({"schema_version":1,
        "provider_calls":state.provider_calls,"reported_tokens":state.provider_tokens,
        "unreported_usage_calls":state.unreported_usage_calls,"turns":state.trace}),
    )?;
    worker::save(&dir.join("agent_state.json"), &serde_json::to_value(state)?)?;
    Ok(())
}

fn short(value: &Value, limit: usize) -> Value {
    let text = serde_json::to_string(value).unwrap_or_default();
    if text.len() <= limit {
        value.clone()
    } else {
        json!({"excerpt":text.chars().take(limit/2).collect::<String>(),"truncated":true})
    }
}
fn session_summary(session: &Session) -> Value {
    json!({"id":session.id,"role":session.role,"kind":session.kind,"task":session.task,
        "status":session.status,"turns":session.turns,"plan":session.plan,
        "last_observation":short(&session.last_observation,3500),"result":session.result})
}
fn prompt_worker(session: &Session) -> Value {
    json!({"id":session.id,"kind":session.kind,"status":session.status,"turns":session.turns,
        "last_observation":if session.status=="completed"{Value::Null}else{short(&session.last_observation,1800)},
        "result":session.result.as_ref().map(|result|short(result,1800))})
}
fn prompt_history(session: &Session) -> Vec<Value> {
    session.history.iter().enumerate().map(|(i, turn)| {
        let decision = &turn["decision"];
        json!({"round":turn["round"],"decision":if decision.is_null(){Value::Null}else{
            json!({"tool":decision["tool"],"arguments":decision["arguments"],
                "summary":short(&decision["summary"],700),"evidence_ids":decision["evidence_ids"]})},
            "observation":if i+1==session.history.len(){
                json!({"see":"last_observation"})
            }else{short(&turn["observation"],1800)}})
    }).collect()
}
pub fn public_state(mut state: Value) -> Value {
    if let Some(planner) = state["planner"].as_object_mut() {
        planner.remove("history");
    }
    if let Some(workers) = state["workers"].as_array_mut() {
        for worker in workers {
            if let Some(w) = worker.as_object_mut() {
                w.remove("history");
            }
        }
    }
    state
}

fn evidence_names(dir: &Path) -> Vec<String> {
    let mut names: Vec<String> = EVIDENCE
        .iter()
        .filter(|n| dir.join(n).is_file())
        .map(|n| (*n).into())
        .collect();
    names.extend(research::names(dir));
    names
}
fn inspect_evidence(dir: &Path, arguments: &Value) -> Result<Value> {
    let name = arguments["artifact"]
        .as_str()
        .context("Missing evidence key")?;
    ensure!(
        EVIDENCE.contains(&name) || research::is_key(name),
        "Evidence key is not in the fixed catalog"
    );
    let mut value = worker::read(&dir.join(name)).context("Evidence is not available yet")?;
    if research::is_key(name) {
        return research::view(name, &value, 0);
    }
    if name == "manifest.json" {
        for role in ["discovery", "holdout"] {
            if let Some(obj) = value[role].as_object_mut() {
                obj.remove("subject_ids");
            }
        }
    }
    if name == "discovery.json" {
        let rows = value["rows"]
            .as_array_mut()
            .context("Discovery rows missing")?;
        if let Some(gene) = arguments["gene"].as_str() {
            rows.retain(|r| r["gene"] == gene);
            ensure!(!rows.is_empty(), "Gene is not in discovery evidence");
        } else {
            rows.sort_by(|a, b| {
                b["score"]
                    .as_f64()
                    .unwrap_or_default()
                    .total_cmp(&a["score"].as_f64().unwrap_or_default())
            });
            rows.truncate(10);
            value["rows_truncated"] = json!(true);
        }
    }
    Ok(json!({"artifact":name,"evidence":short(&value,18_000)}))
}

fn spec(name: &str, purpose: &str, arguments: Value, ready: bool, reason: &str) -> Value {
    json!({"name":name,"purpose":purpose,"arguments_schema":arguments,"ready":ready,
        "why_not_ready":if ready {Value::Null} else {json!(reason)}})
}
fn no_args() -> Value {
    json!({"type":"object","properties":{},"additionalProperties":false})
}
fn inspect_spec() -> Value {
    spec(
        "inspect_evidence",
        "Inspect one available evidence key. Raw cohort matrices are never tools.",
        json!({"type":"object","required":["artifact"],"properties":{"artifact":{"type":"string"},"gene":{"type":"string","description":"Optional discovery gene symbol"}},"additionalProperties":false}),
        true,
        "",
    )
}
fn stop_spec() -> Value {
    spec(
        "stop",
        "Return a concrete stopping reason, retaining partial evidence.",
        json!({"type":"object","required":["reason"],"properties":{"reason":{"type":"string","maxLength":2000}},"additionalProperties":false}),
        true,
        "",
    )
}
fn prerequisites(kind: &str, dir: &Path) -> bool {
    match kind {
        "data" => true,
        "analysis" => dir.join("qc.json").is_file(),
        "critic" => dir.join("discovery.json").is_file(),
        "replication" => {
            worker::read(&dir.join("review.json")).is_ok_and(|r| r["advice"]["llm_used"] == true)
        }
        "verification" => dir.join("replication.json").is_file(),
        _ => false,
    }
}
fn planner_tools(state: &AgentState, dir: &Path) -> Vec<Value> {
    let mut tools = vec![spec(
        "spawn_worker",
        "Create a persistent worker with a bounded task. See worker_options for dependencies.",
        json!({"type":"object","required":["kind","task"],"properties":{"kind":{"enum":KINDS},"task":{"type":"string","minLength":10,"maxLength":1200}},"additionalProperties":false}),
        state.workers.len() < 5,
        "Only five worker kinds exist.",
    )];
    tools[0]["worker_options"]=json!(KINDS.iter().map(|kind|json!({"kind":kind,
        "ready":prerequisites(kind,dir)&&!state.workers.iter().any(|w|w.kind.as_deref()==Some(kind)),
        "existing_session":state.workers.iter().find(|w|w.kind.as_deref()==Some(kind)).map(|w|&w.id)})).collect::<Vec<_>>());
    tools.push(spec("continue_worker","Continue an unfinished worker in the same conversation after an error or a planning boundary.",
        json!({"type":"object","required":["worker_id","message"],"properties":{"worker_id":{"type":"string"},"message":{"type":"string","minLength":10,"maxLength":1200}},"additionalProperties":false}),state.workers.iter().any(can_continue),"No unfinished worker has turns remaining."));
    tools.push(spec("inspect_worker","Read a worker's bounded history and current result.",
        json!({"type":"object","required":["worker_id"],"properties":{"worker_id":{"type":"string"}},"additionalProperties":false}),!state.workers.is_empty(),"No worker exists yet."));
    tools.extend([
        inspect_spec(),
        spec(
            "finish",
            "Request completion. Rust rechecks all scientific evidence and worker completion.",
            no_args(),
            true,
            "",
        ),
        stop_spec(),
    ]);
    tools.extend(research::tools(dir, false));
    tools
}
fn worker_tools(kind: &str, dir: &Path) -> Vec<Value> {
    let has = |n: &str| dir.join(n).is_file();
    let mut tools = vec![];
    let mut add = |name: &str, purpose: &str, ready: bool| {
        tools.push(spec(
            name,
            purpose,
            no_args(),
            ready,
            "Dependency missing or this immutable operation already ran.",
        ))
    };
    match kind {
        "data" => {
            add(
                "prepare_data",
                "Generate the frozen synthetic cohorts once.",
                !has("manifest.json") && !has("discovery_data.json") && !has("holdout_data.json"),
            );
            add(
                "audit_data",
                "Audit discovery values and cohort admission metadata.",
                has("manifest.json") && !has("qc.json"),
            );
        }
        "analysis" => add(
            "discover",
            "Calculate OLS, BH, bootstrap stability and exploratory enrichment on discovery only.",
            has("qc.json") && !has("discovery.json"),
        ),
        "critic" => add(
            "run_critic",
            "Run deterministic critic checks before interpreting the evidence.",
            has("discovery.json") && !has("review.json"),
        ),
        "replication" => {
            add(
                "lock_candidates",
                "Independently rank and freeze candidates in Rust.",
                has("review.json") && !has("registry.json"),
            );
            add(
                "replicate",
                "Evaluate the complete locked family using a single-use holdout permit.",
                has("registry.json") && !has("replication.json"),
            );
        }
        "verification" => {
            add(
                "verify_results",
                "Independently verify numeric claims and family membership in Rust.",
                has("replication.json") && !has("verification.json"),
            );
            add(
                "audit_evidence",
                "Audit frozen hashes, admission, registry and result claims.",
                has("verification.json") && !has("agent_readiness.json"),
            );
        }
        _ => {}
    }
    if kind == "critic" {
        let ready = worker::read(&dir.join("review.json"))
            .is_ok_and(|r| r["advice"]["llm_used"] != true)
            && !has("registry.json");
        tools.push(spec("record_review","Record your evidence-based critic interpretation in summary plus 1–8 limitations. Do this after run_critic and before worker_done.",
            json!({"type":"object","required":["limitations"],"properties":{"limitations":{"type":"array","minItems":1,"maxItems":8,"items":{"type":"string","maxLength":500}}},"additionalProperties":false}),ready,"Run deterministic critic checks first. A recorded review cannot be changed."));
    }
    tools.extend([
        inspect_spec(),
        spec(
            "worker_done",
            "Return this worker's result; Rust checks required artifacts before accepting it.",
            no_args(),
            true,
            "",
        ),
        stop_spec(),
    ]);
    tools.extend(research::tools(dir, false));
    tools
}
fn can_continue(s: &Session) -> bool {
    ["waiting", "failed", "no_progress"].contains(&s.status.as_str()) && s.turns < WORKER_TURNS
}

fn check_fields(value: &Value, required: &[&str], optional: &[&str]) -> Result<()> {
    let object = value.as_object().context("Arguments must be an object")?;
    ensure!(
        required.iter().all(|k| object.contains_key(*k))
            && object
                .keys()
                .all(|k| required.contains(&k.as_str()) || optional.contains(&k.as_str())),
        "Unexpected or missing action fields"
    );
    Ok(())
}
fn text(value: &Value, min: usize, max: usize) -> bool {
    value
        .as_str()
        .is_some_and(|s| (min..=max).contains(&s.chars().count()))
}
fn validate_action(value: &Value, tools: &[Value], evidence: &[String]) -> Result<()> {
    check_fields(
        value,
        &["tool", "arguments", "summary", "plan", "evidence_ids"],
        &[],
    )?;
    let name = value["tool"]
        .as_str()
        .context("Tool name must be a string")?;
    ensure!(
        tools.iter().any(|t| t["name"] == name),
        "Tool is not available to this role"
    );
    ensure!(text(&value["summary"], 1, 4000), "Invalid action summary");
    let plan = value["plan"]
        .as_array()
        .context("Work plan must be an array")?;
    ensure!((1..=12).contains(&plan.len()), "Work plan needs 1–12 items");
    for item in plan {
        check_fields(item, &["task", "status"], &[])?;
        ensure!(
            text(&item["task"], 1, 300)
                && ["pending", "in_progress", "completed"]
                    .contains(&item["status"].as_str().unwrap_or_default()),
            "Invalid work item"
        );
    }
    let refs = value["evidence_ids"]
        .as_array()
        .context("Evidence references must be an array")?;
    ensure!(
        refs.len() <= 32
            && refs
                .iter()
                .all(|r| r.as_str().is_some_and(|s| evidence.iter().any(|e| e == s))),
        "Unknown evidence reference"
    );
    let args = &value["arguments"];
    match name {
        "search_literature" | "open_paper" => research::validate(name, args)?,
        "inspect_evidence" => {
            check_fields(args, &["artifact"], &["gene"])?;
            ensure!(
                args["artifact"]
                    .as_str()
                    .is_some_and(|s| evidence.iter().any(|e| e == s)),
                "Inspect only an available evidence key"
            );
            ensure!(
                args.get("gene").is_none_or(|g| text(g, 1, 100)),
                "Invalid gene symbol"
            );
        }
        "spawn_worker" => {
            check_fields(args, &["kind", "task"], &[])?;
            ensure!(
                KINDS.contains(&args["kind"].as_str().unwrap_or_default())
                    && text(&args["task"], 10, 1200),
                "Invalid worker assignment"
            );
        }
        "continue_worker" => {
            check_fields(args, &["worker_id", "message"], &[])?;
            ensure!(
                text(&args["worker_id"], 1, 100) && text(&args["message"], 10, 1200),
                "Invalid worker continuation"
            );
        }
        "inspect_worker" => {
            check_fields(args, &["worker_id"], &[])?;
            ensure!(text(&args["worker_id"], 1, 100), "Invalid worker id");
        }
        "record_review" => {
            check_fields(args, &["limitations"], &[])?;
            ensure!(
                args["limitations"].as_array().is_some_and(
                    |v| (1..=8).contains(&v.len()) && v.iter().all(|s| text(s, 1, 500))
                ),
                "Invalid critic limitations"
            );
        }
        "stop" => {
            check_fields(args, &["reason"], &[])?;
            ensure!(text(&args["reason"], 1, 2000), "Invalid stop reason");
        }
        _ => check_fields(args, &[], &[])?,
    }
    Ok(())
}

fn action_rejection(response: &Value, tools: &[Value], evidence: &[String]) -> Option<Value> {
    if let Some(error) = response["validation_error"].as_str() {
        return Some(json!({"action_rejected":error,"adapter_validation_error":error}));
    }
    validate_action(&response["decision"], tools, evidence)
        .err()
        .map(|error| json!({"action_rejected":error.to_string()}))
}

fn verify_frozen(app: &App, id: &str, state: &AgentState) -> Result<()> {
    let dir = directory(app, id);
    let run = app.store.get(id)?.context("Run disappeared")?;
    gates::verify_file(&dir.join("plan.json"), &run.plan_sha256)?;
    for (name, sha) in &state.artifact_hashes {
        gates::verify_file(&dir.join(name), sha)?;
    }
    if let Some(sha) = run.registry_sha256 {
        gates::verify_file(&dir.join("registry.json"), &sha)?;
    }
    Ok(())
}
fn freeze_artifacts(dir: &Path, state: &mut AgentState, names: &[&str]) -> Result<()> {
    for name in names {
        if dir.join(name).is_file() {
            state
                .artifact_hashes
                .insert((*name).into(), gates::hash(&fs::read(dir.join(name))?));
        }
    }
    Ok(())
}
fn context(
    app: &App,
    id: &str,
    state: &AgentState,
    index: Option<usize>,
    tools: &[Value],
) -> Result<Value> {
    let run = app.store.get(id)?.context("Run disappeared")?;
    let session = state.session(index);
    Ok(
        json!({"role":session.role,"session_id":session.id,"round":session.turns+1,
        "task":session.task,"worker_kind":session.kind,"plan":session.plan,
        "last_observation":short(&session.last_observation,12_000),"session_history":prompt_history(session),
        "agent_work_plan":if index.is_some(){json!(state.planner.plan)}else{Value::Null},
        "workers":state.workers.iter().filter(|w|w.id!=session.id).map(prompt_worker).collect::<Vec<_>>(),
        "run":{"id":run.id,"status":run.status,"stage":run.stage,"frozen_plan":run.plan,
            "plan_sha256":run.plan_sha256,"registry_sha256":run.registry_sha256,"holdout_used":run.holdout_used},
        "steering_messages":state.steering,
        "budgets":{"model_calls_remaining":MODEL_CALLS.saturating_sub(state.provider_calls),
            "reported_tokens_remaining":TOKEN_BUDGET.saturating_sub(state.provider_tokens),
            "session_turns_remaining":if index.is_some(){WORKER_TURNS.saturating_sub(session.turns)}else{PLANNER_TURNS.saturating_sub(session.turns)}},
        "evidence":evidence_names(&directory(app,id)),"tools":tools}),
    )
}

/// Each call has its own files. Conversation snapshots never share IO with a run.
async fn model_at(app: &App, id: &str, request: &Value, command: &str, io: &Path) -> Result<Value> {
    fs::create_dir_all(io)?;
    worker::save(&io.join("agent_request.json"), request)?;
    let run = app.store.get(id)?.context("Run disappeared")?;
    if command == "agent-turn" {
        fs::copy(directory(app, id).join("plan.json"), io.join("plan.json"))?;
    }
    let result = worker::tool_at(app, id, command, &[("--plan-sha", run.plan_sha256)], io).await;
    match result {
        Ok(()) => worker::read(&io.join("agent_response.json")),
        Err(error) => Ok(json!({"error":error.to_string()})),
    }
}
fn clean_io(io: &Path) {
    for name in [
        "plan.json",
        "agent_request.json",
        "agent_response.json",
        "tool_agent-turn.json",
    ] {
        let _ = fs::remove_file(io.join(name));
    }
    let _ = fs::remove_dir(io);
}

async fn choose(
    app: &App,
    id: &str,
    state: &mut AgentState,
    index: Option<usize>,
    tools: &[Value],
) -> Result<usize> {
    let request = context(app, id, state, index, tools)?;
    let call = state.trace.len();
    let session = state.session(index);
    state.trace.push(
        json!({"call":call+1,"at":timestamp(),"session_id":session.id,"role":session.role,
        "round":session.turns+1,"request":request,"response":null,"observation":null}),
    );
    state.provider_calls += 1;
    state.session_mut(index).turns += 1;
    save_state(app, id, state)?;
    let io = directory(app, id).join(format!(".turn-{}", Uuid::new_v4()));
    let response = model_at(app, id, &request, "agent-turn", &io).await?;
    clean_io(&io);
    if let Some(tokens) = response["provider"]["tokens"].as_u64() {
        state.provider_tokens = state.provider_tokens.saturating_add(tokens);
    } else {
        state.unreported_usage_calls += 1;
    }
    state.consecutive_provider_errors = if response["error"].is_string() {
        state.consecutive_provider_errors + 1
    } else {
        0
    };
    state.trace[call]["response"] = response.clone();
    let evidence = evidence_names(&directory(app, id));
    if response["error"].is_string() {
        state.trace[call]["rejection"] = json!({"provider_error":response["error"]});
    } else if let Some(rejection) = action_rejection(&response, tools, &evidence).or_else(|| {
        research::validate_citations(&directory(app, id), &response["decision"])
            .err()
            .map(|e| json!({"action_rejected":e.to_string()}))
    }) {
        state.session_mut(index).invalid_actions += 1;
        state.trace[call]["rejection"] = rejection;
    } else {
        let decision = &response["decision"];
        // Continuing the same worker is progress when its turns or evidence changed.
        let progress = json!({"artifacts":state.artifact_hashes,"workers":if index.is_none(){
            json!(state.workers.iter().map(|w|json!({"id":w.id,"turns":w.turns,"status":w.status})).collect::<Vec<_>>())
        }else{Value::Null}});
        let session = state.session_mut(index);
        session.plan = decision["plan"].as_array().cloned().unwrap_or_default();
        session.invalid_actions = 0;
        let signature=gates::hash(serde_json::to_string(&json!({"tool":decision["tool"],"arguments":decision["arguments"],"progress":progress}))?.as_bytes());
        if session.repeated_action == signature {
            session.repeats += 1;
        } else {
            session.repeated_action = signature;
            session.repeats = 1;
        }
        if session.repeats > 2 {
            state.trace[call]["rejection"] = json!({"action_rejected":"Repeated identical action without new evidence; choose another action."});
        }
        app.store.event(id,if index.is_some(){"worker_action"}else{"planner_action"},&state.session(index).id,
            decision["summary"].as_str().unwrap_or_default(),json!({"tool":decision["tool"],"arguments":decision["arguments"],"plan":decision["plan"],"evidence_ids":decision["evidence_ids"]}))?;
    }
    save_state(app, id, state)?;
    Ok(call)
}

fn observe(
    app: &App,
    id: &str,
    state: &mut AgentState,
    index: Option<usize>,
    call: usize,
    observation: Value,
) -> Result<()> {
    state.trace[call]["observation"] = observation.clone();
    let response = &state.trace[call]["response"];
    let history = json!({"round":state.trace[call]["round"],"decision":response["decision"],
        "assistant_text":if response["decision"].is_null(){short(&response["assistant_text"],3000)}else{Value::Null},
        "observation":short(&observation,6000)});
    let session = state.session_mut(index);
    session.last_observation = observation.clone();
    session.history.push(history);
    if session.history.len() > 5 {
        session.history.remove(0);
    }
    app.store.event(id,if index.is_some(){"worker_observation"}else{"planner_observation"},"RUST TOOL RUNNER",
        "Returned the actual action result to the agent",json!({"session_id":state.session(index).id,
            "tool":state.trace[call]["response"]["decision"]["tool"],"observation":short(&observation,4500)}))?;
    save_state(app, id, state)
}

fn interruption(
    app: &App,
    id: &str,
    state: &AgentState,
    started: Instant,
) -> Result<Option<String>> {
    if app.store.stop_requested(id)? {
        return Ok(Some("Stopped at the user's request".into()));
    }
    if started.elapsed() >= ELAPSED {
        return Ok(Some("15-minute agent time budget exhausted".into()));
    }
    if state.provider_tokens >= TOKEN_BUDGET {
        return Ok(Some("Reported provider-token budget exhausted".into()));
    }
    if state.consecutive_provider_errors >= 3 {
        return Ok(Some(
            "Provider unavailable after three bounded attempts; no offline substitution".into(),
        ));
    }
    Ok(None)
}
fn provider_retry_delay(consecutive_errors: usize) -> Duration {
    Duration::from_secs(match consecutive_errors {
        1 => 2,
        2 => 6,
        _ => 0,
    })
}
async fn wait_before_retry(app: &App, id: &str, consecutive_errors: usize) -> Result<()> {
    let delay = provider_retry_delay(consecutive_errors);
    if !delay.is_zero() {
        app.store.event(
            id,
            "provider_retry",
            "RUST TOOL RUNNER",
            "Waiting briefly before the next bounded provider attempt",
            json!({"consecutive_errors":consecutive_errors,"delay_seconds":delay.as_secs()}),
        )?;
        tokio::time::sleep(delay).await;
    }
    Ok(())
}
fn data_blocker(message: &str) -> bool {
    [
        "cohort_overlap",
        "confounded_design",
        "label_conflict",
        "insufficient_samples",
        "independence_unverified",
        "incompatible",
        "invalid_expression",
        "missing_expression",
        "invalid_ids",
        "duplicate_subjects",
        "invalid_labels",
    ]
    .iter()
    .any(|code| message.contains(code))
}
fn required_worker(kind: &str, dir: &Path) -> Result<()> {
    let read = |name: &str| worker::read(&dir.join(name));
    match kind {
        "data" => ensure!(
            read("qc.json")?["passed"] == true,
            "Cohort admission must pass before worker completion"
        ),
        "analysis" => ensure!(
            read("discovery.json")?["rows"].is_array(),
            "Discovery evidence is missing"
        ),
        "critic" => {
            let review = read("review.json")?;
            ensure!(
                review["checks"]
                    .as_array()
                    .is_some_and(|v| !v.is_empty() && v.iter().all(|c| c["passed"] == true)),
                "Critic checks have not passed"
            );
            ensure!(
                review["advice"]["llm_used"] == true,
                "Critic must record its model interpretation after deterministic checks"
            );
        }
        "replication" => {
            read("registry.json")?;
            read("replication.json")?;
        }
        "verification" => ensure!(
            read("verification.json")?["verified"] == true
                && read("agent_readiness.json")?["verified"] == true,
            "Independent verification and evidence audit are required"
        ),
        _ => bail!("Unknown worker kind"),
    }
    Ok(())
}

fn verified_results(app: &App, id: &str) -> Result<Value> {
    let dir = directory(app, id);
    let run = app.store.get(id)?.context("Run disappeared")?;
    let registry = worker::read(&dir.join("registry.json"))?;
    let replication = worker::read(&dir.join("replication.json"))?;
    let candidates = registry["candidates"]
        .as_array()
        .context("Invalid candidate family")?;
    if candidates.is_empty() {
        ensure!(
            replication["skipped"] == true
                && replication["rows"].as_array().is_some_and(Vec::is_empty)
                && !run.holdout_used,
            "Null result must leave the holdout unopened"
        );
        return Ok(
            json!({"outcome":"null","locked":0,"replicated":0,"not_replicated":0,"inconclusive":0,"verified":true}),
        );
    }
    ensure!(
        run.holdout_used,
        "Replication requires a consumed holdout permit"
    );
    gates::verify_replication(
        &replication,
        &registry,
        &run.plan,
        &run.plan_sha256,
        run.registry_sha256
            .as_deref()
            .context("Registry digest missing")?,
    )
}
fn audit_inputs(app: &App, id: &str, state: &AgentState) -> Result<Value> {
    verify_frozen(app, id, state)?;
    let dir = directory(app, id);
    let run = app.store.get(id)?.context("Run disappeared")?;
    let manifest = worker::read(&dir.join("manifest.json"))?;
    for role in ["discovery", "holdout"] {
        gates::verify_file(
            &dir.join(format!("{role}_data.json")),
            manifest["sha256"][role]
                .as_str()
                .context("Cohort digest missing")?,
        )?;
    }
    for kind in ["data", "analysis", "critic", "replication"] {
        required_worker(kind, &dir)?;
    }
    let discovery = worker::read(&dir.join("discovery.json"))?;
    let discovery_sha = gates::hash(&fs::read(dir.join("discovery.json"))?);
    let expected =
        gates::select_candidates(&discovery, &run.plan, &run.plan_sha256, &discovery_sha)?;
    ensure!(
        expected == worker::read(&dir.join("registry.json"))?,
        "Frozen registry differs from independent Rust selection"
    );
    let verified = verified_results(app, id)?;
    let saved = worker::read(&dir.join("verification.json"))?;
    for key in [
        "outcome",
        "locked",
        "replicated",
        "not_replicated",
        "inconclusive",
        "verified",
    ] {
        ensure!(
            saved[key] == verified[key],
            "Saved verification disagrees with numeric evidence: {key}"
        );
    }
    Ok(verified)
}

async fn execute_worker(
    app: &App,
    id: &str,
    state: &mut AgentState,
    index: usize,
    decision: &Value,
    provider: &Value,
) -> Result<Value> {
    let dir = directory(app, id);
    let kind = state.workers[index]
        .kind
        .as_deref()
        .context("Worker kind missing")?
        .to_string();
    let catalog = worker_tools(&kind, &dir);
    let name = decision["tool"].as_str().context("Missing tool")?;
    let spec = catalog
        .iter()
        .find(|s| s["name"] == name)
        .context("Tool is not authorized for this worker")?;
    ensure!(
        spec["ready"] == true,
        "Tool prerequisite rejected: {}",
        spec["why_not_ready"]
    );
    verify_frozen(app, id, state)?;
    let args = &decision["arguments"];
    let run = app.store.get(id)?.context("Run disappeared")?;
    let plan_args = [("--plan-sha", run.plan_sha256.clone())];
    let result = match name {
        "search_literature" | "open_paper" => {
            let result = research::execute(app, &dir, name, args, false).await?;
            for name in research::names(&dir) {
                freeze_artifacts(&dir, state, &[&name])?;
            }
            result
        }
        "inspect_evidence" => inspect_evidence(&dir, args)?,
        "prepare_data" => {
            worker::tool(
                app,
                id,
                "prepare",
                &[
                    ("--seed", run.plan["seed"].to_string()),
                    (
                        "--scenario",
                        run.plan["scenario"]
                            .as_str()
                            .context("Missing scenario")?
                            .into(),
                    ),
                ],
            )
            .await?;
            freeze_artifacts(
                &dir,
                state,
                &["manifest.json", "discovery_data.json", "holdout_data.json"],
            )?;
            inspect_evidence(&dir, &json!({"artifact":"manifest.json"}))?
        }
        "audit_data" => {
            worker::tool(app, id, "audit", &plan_args).await?;
            freeze_artifacts(&dir, state, &["qc.json"])?;
            worker::read(&dir.join("qc.json"))?
        }
        "discover" => {
            required_worker("data", &dir)?;
            worker::tool(app, id, "discover", &plan_args).await?;
            freeze_artifacts(&dir, state, &["discovery.json", "environment.json"])?;
            inspect_evidence(&dir, &json!({"artifact":"discovery.json"}))?
        }
        "run_critic" => {
            required_worker("analysis", &dir)?;
            worker::tool(app, id, "review-rules", &plan_args).await?;
            freeze_artifacts(&dir, state, &["review.json"])?;
            worker::read(&dir.join("review.json"))?
        }
        "record_review" => {
            ensure!(
                decision["evidence_ids"]
                    .as_array()
                    .is_some_and(|v| v.iter().any(|r| r == "discovery.json")),
                "Critic must reference discovery.json"
            );
            let mut review = worker::read(&dir.join("review.json"))?;
            review["advice"] = provider.clone();
            review["advice"]["role"] = json!("CRITIC_WORKER");
            review["advice"]["summary"] = decision["summary"].clone();
            review["advice"]["evidence_ids"] = decision["evidence_ids"].clone();
            review["advice"]["limitations"] = args["limitations"].clone();
            review["advice"]["advisory_only"] = json!(true);
            // Mandatory scientific limitations remain independent of model wording.
            review["model_limitations"] = args["limitations"].clone();
            worker::save(&dir.join("review.json"), &review)?;
            freeze_artifacts(&dir, state, &["review.json"])?;
            json!({"recorded":true,"advisory_only":true})
        }
        "lock_candidates" => {
            required_worker("critic", &dir)?;
            ensure!(
                run.registry_sha256.is_none() && !run.holdout_used,
                "Candidate lock is immutable"
            );
            let discovery = worker::read(&dir.join("discovery.json"))?;
            let sha = gates::hash(&fs::read(dir.join("discovery.json"))?);
            let registry = gates::select_candidates(&discovery, &run.plan, &run.plan_sha256, &sha)?;
            let registry_sha = worker::save(&dir.join("registry.json"), &registry)?;
            app.store.registry(id, &registry_sha)?;
            json!({"registry_sha256":registry_sha,"candidates":registry["candidates"]})
        }
        "replicate" => {
            let registry = worker::read(&dir.join("registry.json"))?;
            let registry_sha = run
                .registry_sha256
                .context("Candidate registry is not locked in SQLite")?;
            gates::verify_file(&dir.join("registry.json"), &registry_sha)?;
            ensure!(
                !run.holdout_used,
                "Holdout was already consumed; it cannot be retried"
            );
            if registry["candidates"]
                .as_array()
                .context("Invalid candidate family")?
                .is_empty()
            {
                worker::save(
                    &dir.join("replication.json"),
                    &json!({"skipped":true,"reason":"No discovery candidates; holdout remains unopened","rows":[],"family_size":0}),
                )?;
                app.store.event(
                    id,
                    "replicate",
                    "VALIDATOR",
                    "Null discovery: holdout not opened",
                    json!({"holdout_used":false}),
                )?;
            } else {
                app.store.consume_holdout(id)?;
                app.store.event(
                    id,
                    "replicate",
                    "VALIDATOR",
                    "One-use holdout permit consumed; evaluating the complete locked family",
                    json!({"holdout_used":true,"registry_sha256":registry_sha}),
                )?;
                worker::tool(
                    app,
                    id,
                    "replicate",
                    &[
                        ("--plan-sha", run.plan_sha256),
                        ("--registry-sha", registry_sha),
                    ],
                )
                .await?;
            }
            freeze_artifacts(&dir, state, &["replication.json"])?;
            worker::read(&dir.join("replication.json"))?
        }
        "verify_results" => {
            let mut result = verified_results(app, id)?;
            result["synthetic"] = json!(true);
            result["verified_by"] = json!("Independent Rust numeric and family checks");
            worker::save(&dir.join("verification.json"), &result)?;
            freeze_artifacts(&dir, state, &["verification.json"])?;
            result
        }
        "audit_evidence" => {
            let result = audit_inputs(app, id, state)?;
            let readiness = json!({"verified":true,"scientific_artifact_hashes":state.artifact_hashes,
                "plan_sha256":run.plan_sha256,"registry_sha256":run.registry_sha256,
                "holdout_used":run.holdout_used,"outcome":result["outcome"],
                "checks":["frozen input hashes","cohort admission","independent candidate selection","critic gates","single-use holdout state","numeric result claims"]});
            worker::save(&dir.join("agent_readiness.json"), &readiness)?;
            freeze_artifacts(&dir, state, &["agent_readiness.json"])?;
            readiness
        }
        "worker_done" => {
            required_worker(&kind, &dir)?;
            state.workers[index].status = "completed".into();
            state.workers[index].result = Some(
                json!({"summary":decision["summary"],"evidence_ids":decision["evidence_ids"]}),
            );
            json!({"worker_completed":true,"kind":kind})
        }
        "stop" => {
            state.workers[index].status = "blocked".into();
            state.workers[index].result = Some(json!({"reason":args["reason"]}));
            json!({"worker_stopped":true,"reason":args["reason"]})
        }
        _ => bail!("Unknown worker tool"),
    };
    state.tool_actions += 1;
    Ok(result)
}

async fn run_worker(
    app: &App,
    id: &str,
    state: &mut AgentState,
    index: usize,
    started: Instant,
) -> Result<()> {
    state.workers[index].status = "working".into();
    save_state(app, id, state)?;
    for _ in 0..WORKER_SLICE {
        if let Some(reason) = interruption(app, id, state, started)? {
            state.workers[index].status = "stopped".into();
            state.workers[index].result = Some(json!({"reason":reason}));
            break;
        }
        if state.provider_calls >= MODEL_CALLS || state.workers[index].turns >= WORKER_TURNS {
            state.workers[index].status = "budget_stopped".into();
            state.workers[index].result =
                Some(json!({"reason":"Worker or model-call budget exhausted"}));
            break;
        }
        wait_before_retry(app, id, state.consecutive_provider_errors).await?;
        if let Some(reason) = interruption(app, id, state, started)? {
            state.workers[index].status = "stopped".into();
            state.workers[index].result = Some(json!({"reason":reason}));
            break;
        }
        let kind = state.workers[index]
            .kind
            .clone()
            .context("Worker kind missing")?;
        let tools = worker_tools(&kind, &directory(app, id));
        let call = choose(app, id, state, Some(index), &tools).await?;
        let response = state.trace[call]["response"].clone();
        let observation = if let Some(reason) = interruption(app, id, state, started)? {
            state.workers[index].status = "stopped".into();
            state.workers[index].result = Some(json!({"reason":reason}));
            json!({"action_cancelled":reason})
        } else if let Some(rejection) = state.trace[call].get("rejection") {
            rejection.clone()
        } else {
            match execute_worker(
                app,
                id,
                state,
                index,
                &response["decision"],
                &response["provider"],
            )
            .await
            {
                Ok(result) => json!({"ok":true,"result":result}),
                Err(error) => {
                    let message = error.to_string();
                    if kind == "data" && data_blocker(&message) {
                        state.workers[index].status = "blocked".into();
                        state.workers[index].result = Some(json!({"blocker":message}));
                    }
                    json!({"ok":false,"tool_error":message,"recoverable":state.workers[index].status=="working"})
                }
            }
        };
        observe(app, id, state, Some(index), call, observation)?;
        if state.workers[index].status != "working" {
            break;
        }
        if state.workers[index].repeats >= 4 || state.workers[index].invalid_actions >= 4 {
            state.workers[index].status = "no_progress".into();
            state.workers[index].result = Some(
                json!({"reason":"Repeated invalid or unchanged actions; planner must reassess"}),
            );
            break;
        }
    }
    if state.workers[index].status == "working" {
        state.workers[index].status = "waiting".into();
    }
    save_state(app, id, state)
}

fn completion_checks(app: &App, id: &str, state: &AgentState) -> Result<Value> {
    let verified = audit_inputs(app, id, state)?;
    for kind in KINDS {
        ensure!(
            state
                .workers
                .iter()
                .any(|w| w.kind.as_deref() == Some(kind) && w.status == "completed"),
            "Required {kind} worker has not completed"
        );
        required_worker(kind, &directory(app, id))?;
    }
    let readiness = worker::read(&directory(app, id).join("agent_readiness.json"))?;
    ensure!(
        readiness["verified"] == true,
        "Independent evidence audit is missing"
    );
    for (name, sha) in readiness["scientific_artifact_hashes"]
        .as_object()
        .context("Audit hashes missing")?
    {
        gates::verify_file(
            &directory(app, id).join(name),
            sha.as_str().context("Invalid audit hash")?,
        )?;
    }
    Ok(verified)
}
fn finish(
    app: &App,
    id: &str,
    state: &mut AgentState,
    started: Instant,
    call: usize,
) -> Result<()> {
    let mut result = completion_checks(app, id, state)?;
    let dir = directory(app, id);
    result["synthetic"] = json!(true);
    result["llm_used"] = json!(true);
    result["model"] = json!(state.model);
    result["tokens"] = if state.unreported_usage_calls == 0 {
        json!(state.provider_tokens)
    } else {
        Value::Null
    };
    result["reported_tokens"] = json!(state.provider_tokens);
    result["provider_cost"] = Value::Null;
    result["tool_calls"] = json!(state.tool_actions);
    result["duration_ms"] = json!(started.elapsed().as_millis());
    result["agent_loop"] = json!({"version":1,"planner_rounds":state.planner.turns,
        "worker_sessions":state.workers.iter().map(session_summary).collect::<Vec<_>>(),
        "provider_calls":state.provider_calls,"reported_tokens":state.provider_tokens,
        "unreported_usage_calls":state.unreported_usage_calls,"tool_actions":state.tool_actions,
        "stopping_reason":"Independently verified completion","steering_delivered":state.steering_delivered});
    // The transaction checks late hints/stop BEFORE changing any sealed files.
    app.store.complete_agent(id, || {
        state.trace[call]["observation"] =
            json!({"ok":true,"completed":true,"independently_verified":true});
        state.planner.last_observation = state.trace[call]["observation"].clone();
        if let Some(last) = state.planner.history.last_mut() {
            last["observation"] = state.trace[call]["observation"].clone();
        }
        state.planner.status = "completed".into();
        state.planner.result = Some(json!({"summary":"Independently verified completion"}));
        save_state(app, id, state)?;
        // Keep verification.json as the independently checked scientific summary.
        result["sealed_manifest_sha256"] = json!(worker::seal(&dir)?);
        Ok(result)
    })?;
    Ok(())
}

async fn planner_action(
    app: &App,
    id: &str,
    state: &mut AgentState,
    decision: &Value,
    started: Instant,
) -> Result<Value> {
    verify_frozen(app, id, state)?;
    let args = &decision["arguments"];
    match decision["tool"].as_str().unwrap_or_default() {
        "search_literature" | "open_paper" => {
            let dir = directory(app, id);
            let result = research::execute(
                app,
                &dir,
                decision["tool"].as_str().unwrap_or_default(),
                args,
                false,
            )
            .await?;
            for name in research::names(&dir) {
                freeze_artifacts(&dir, state, &[&name])?;
            }
            Ok(result)
        }
        "inspect_evidence" => inspect_evidence(&directory(app, id), args),
        "inspect_worker" => {
            let w = state
                .workers
                .iter()
                .find(|w| w.id == args["worker_id"].as_str().unwrap_or_default())
                .context("Unknown worker id")?;
            Ok(json!({"worker":session_summary(w),"history":w.history}))
        }
        "spawn_worker" => {
            let kind = args["kind"].as_str().context("Missing worker kind")?;
            ensure!(
                !state
                    .workers
                    .iter()
                    .any(|w| w.kind.as_deref() == Some(kind)),
                "This kind already has a session; use continue_worker or inspect_worker"
            );
            ensure!(
                state.workers.len() < 5 && prerequisites(kind, &directory(app, id)),
                "Worker dependencies are not ready"
            );
            let session = Session::new(
                format!("worker-{}", state.workers.len() + 1),
                "worker",
                Some(kind.into()),
                args["task"].as_str().unwrap_or_default().into(),
            );
            state.workers.push(session);
            let index = state.workers.len() - 1;
            app.store.event(
                id,
                "worker_spawned",
                "PLANNER",
                "Created a separate model worker session",
                session_summary(&state.workers[index]),
            )?;
            run_worker(app, id, state, index, started).await?;
            Ok(json!({"worker":prompt_worker(&state.workers[index])}))
        }
        "continue_worker" => {
            let index = state
                .workers
                .iter()
                .position(|w| w.id == args["worker_id"].as_str().unwrap_or_default())
                .context("Unknown worker id")?;
            ensure!(
                can_continue(&state.workers[index]),
                "Worker is complete, blocked, or has exhausted its turn budget"
            );
            state.workers[index].last_observation = json!({"previous":short(&state.workers[index].last_observation,4000),"planner_message":args["message"]});
            run_worker(app, id, state, index, started).await?;
            Ok(json!({"worker":prompt_worker(&state.workers[index])}))
        }
        "finish" => Ok(json!({"completion_requested":true})),
        "stop" => Ok(json!({"stopped":true,"reason":args["reason"]})),
        _ => bail!("Planner tool is not authorized"),
    }
}

pub async fn run(app: &App, id: &str, started: Instant) -> Result<()> {
    let run = app.store.get(id)?.context("Unknown run")?;
    let mut state = AgentState::new(
        run.plan["llm_model"]
            .as_str()
            .context("Model missing")?
            .into(),
    );
    freeze_artifacts(
        &directory(app, id),
        &mut state,
        &["gene_sets.json", "references.json", "code_snapshot.json"],
    )?;
    save_state(app, id, &state)?;
    app.store.event(
        id,
        "agent_start",
        "PLANNER",
        "Started model-driven planning, worker sessions and evidence verification",
        limits(),
    )?;
    let mut reason = String::new();
    for _ in 0..PLANNER_TURNS {
        if let Some(stop) = interruption(app, id, &state, started)? {
            reason = stop;
            break;
        }
        if state.provider_calls >= MODEL_CALLS {
            reason = "Provider-call budget exhausted".into();
            break;
        }
        wait_before_retry(app, id, state.consecutive_provider_errors).await?;
        if let Some(stop) = interruption(app, id, &state, started)? {
            reason = stop;
            break;
        }
        let hints = app
            .store
            .deliver_hints(id, (state.planner.turns + 1) as u64)?;
        state.steering_delivered += hints.len();
        if !hints.is_empty() {
            state.steering.extend(hints);
            if state.steering.len() > 12 {
                state.steering.drain(..state.steering.len() - 12);
            }
        }
        let tools = planner_tools(&state, &directory(app, id));
        let call = choose(app, id, &mut state, None, &tools).await?;
        let response = state.trace[call]["response"].clone();
        let observation = if let Some(stop) = interruption(app, id, &state, started)? {
            reason = stop.clone();
            json!({"action_cancelled":stop})
        } else if let Some(rejection) = state.trace[call].get("rejection") {
            rejection.clone()
        } else {
            state.tool_actions += 1;
            match planner_action(app, id, &mut state, &response["decision"], started).await {
                Ok(result) => json!({"ok":true,"result":result}),
                Err(error) => json!({"ok":false,"tool_error":error.to_string(),"recoverable":true}),
            }
        };
        observe(app, id, &mut state, None, call, observation.clone())?;
        if observation["result"]["completion_requested"] == true {
            match finish(app, id, &mut state, started, call) {
                Ok(()) => return Ok(()),
                Err(error) => {
                    let rejected = json!({"ok":false,"completion_rejected":error.to_string(),"recoverable":true});
                    // Replace this turn's pending completion observation with its actual denial.
                    state.planner.status = "working".into();
                    state.planner.result = None;
                    state.trace[call]["observation"] = rejected.clone();
                    state.planner.last_observation = rejected.clone();
                    if let Some(last) = state.planner.history.last_mut() {
                        last["observation"] = rejected.clone();
                    }
                    app.store.event(
                        id,
                        "completion_rejected",
                        "VALIDATOR",
                        "Rust rejected the completion request; planner must continue",
                        rejected,
                    )?;
                    save_state(app, id, &state)?;
                }
            }
        }
        if observation["result"]["stopped"] == true {
            reason = observation["result"]["reason"]
                .as_str()
                .unwrap_or("Agent stopped")
                .into();
            break;
        }
        if !reason.is_empty() {
            break;
        }
        if state
            .workers
            .iter()
            .any(|w| w.result.as_ref().is_some_and(|r| r["blocker"].is_string()))
        {
            reason = state
                .workers
                .iter()
                .find_map(|w| w.result.as_ref()?.get("blocker")?.as_str())
                .unwrap_or("Data admission failed")
                .into();
            break;
        }
        if state.planner.repeats >= 4 || state.planner.invalid_actions >= 4 {
            reason = "Planner made no progress after repeated invalid or unchanged actions".into();
            break;
        }
    }
    if reason.is_empty() {
        reason = "Planner turn budget exhausted before verified completion".into();
    }
    if let Some(stop) = interruption(app, id, &state, started)? {
        reason = stop;
    }
    let status = if data_blocker(&reason) {
        "blocked"
    } else {
        "stopped"
    };
    state.planner.status = status.into();
    state.planner.result = Some(json!({"reason":reason}));
    save_state(app, id, &state)?;
    let result = json!({"outcome":status,"verified":false,"synthetic":true,
        "llm_used":state.trace.iter().any(|t|t["response"]["provider"]["llm_used"]==true),
        "stopping_reason":reason,"model":state.model,
        "agent_loop":{"planner_rounds":state.planner.turns,"provider_calls":state.provider_calls,
            "reported_tokens":state.provider_tokens,"unreported_usage_calls":state.unreported_usage_calls,
            "tool_actions":state.tool_actions,"stopping_reason":reason,
            "worker_sessions":state.workers.iter().map(session_summary).collect::<Vec<_>>()},
        "sealed_manifest_sha256":worker::seal(&directory(app,id))?});
    app.store.finish_agent(id, status, &result, Some(&reason))?;
    Ok(())
}

fn main_snapshot(app: &App, id: &str, question: &str, io: &Path) -> Result<Value> {
    let run = app.store.get(id)?.context("Run disappeared")?;
    let dir = directory(app, id);
    gates::verify_file(&dir.join("plan.json"), &run.plan_sha256)?;
    if let Some(sha) = run
        .result
        .as_ref()
        .and_then(|r| r["sealed_manifest_sha256"].as_str())
    {
        worker::verify_seal(&dir, sha)?;
    }
    let names = evidence_names(&dir);
    // Copy bytes once; every read-only turn inspects these exact bytes.
    for name in &names {
        fs::copy(dir.join(name), io.join(name))?;
    }
    let state = worker::read(&dir.join("agent_state.json"))
        .map(public_state)
        .unwrap_or(Value::Null);
    let hashes: BTreeMap<String, String> = names
        .iter()
        .map(|name| Ok((name.clone(), gates::hash(&fs::read(io.join(name))?))))
        .collect::<Result<_>>()?;
    let events = app.store.events(id)?;
    let history = app
        .store
        .messages(id)?
        .into_iter()
        .filter(|m| m.kind == "question" && m.status == "answered")
        .rev()
        .take(4)
        .map(|m| json!({"question":m.text,"answer":m.response.as_ref().map(|r|&r["answer"])}))
        .collect::<Vec<_>>();
    let mut tools = vec![
        inspect_spec(),
        spec(
            "answer",
            "Answer the user in summary with evidence references.",
            no_args(),
            true,
            "",
        ),
    ];
    tools.extend(research::tools(io, true));
    Ok(
        json!({"role":"main","session_id":io.file_name().and_then(|n|n.to_str()),"snapshot_at":timestamp(),
        "user_question":question,"question_history":history,"agent_status":short(&state,15_000),
        "snapshot_hashes":hashes,
        "run":{"id":run.id,"status":run.status,"stage":run.stage,"frozen_plan":run.plan,"result":run.result,"holdout_used":run.holdout_used},
        "recent_events":events.iter().rev().take(10).rev().map(|e|json!({"at":e["at"],"actor":e["actor"],"message":e["message"]})).collect::<Vec<_>>(),
        "evidence":names,"tools":tools}),
    )
}
pub async fn answer_question(app: &App, id: &str, message_id: &str, question: &str) -> Result<()> {
    app.store.answer_message(message_id, "answering", None)?;
    let io = app.root.join("runtime/chats").join(id).join(message_id);
    fs::create_dir_all(&io)?;
    let mut request = main_snapshot(app, id, question, &io)?;
    worker::snapshot_code(app, &io)?;
    let snapshot_at = request["snapshot_at"].clone();
    let mut trace = vec![];
    let mut history = vec![];
    let mut tokens = 0u64;
    let mut unknown = 0usize;
    let mut consecutive_errors = 0usize;
    for round in 1..=4 {
        tokio::time::sleep(provider_retry_delay(consecutive_errors)).await;
        request["round"] = json!(round);
        request["session_history"] = json!(history);
        request["evidence"] = json!(evidence_names(&io));
        let mut tools = vec![
            inspect_spec(),
            spec(
                "answer",
                "Answer the user in summary with evidence references.",
                no_args(),
                true,
                "",
            ),
        ];
        tools.extend(research::tools(&io, true));
        request["tools"] = json!(tools);
        for name in research::names(&io) {
            if let Some(sha) = request["snapshot_hashes"][&name].as_str() {
                gates::verify_file(&io.join(&name), sha)?;
            } else {
                request["snapshot_hashes"][&name] = json!(gates::hash(&fs::read(io.join(&name))?));
            }
        }
        let response = model_at(app, id, &request, "agent-chat-turn", &io).await?;
        if let Some(usage) = response["provider"]["tokens"].as_u64() {
            tokens = tokens.saturating_add(usage);
        } else {
            unknown += 1;
        }
        let tools = request["tools"].as_array().context("Chat tools missing")?;
        let evidence = evidence_names(&io);
        let decision = &response["decision"];
        let observation = if response["error"].is_string() {
            consecutive_errors += 1;
            json!({"provider_error":response["error"]})
        } else if let Some(rejection) =
            action_rejection(&response, tools, &evidence).or_else(|| {
                research::validate_citations(&io, decision)
                    .err()
                    .map(|e| json!({"action_rejected":e.to_string()}))
            })
        {
            consecutive_errors = 0;
            rejection
        } else if decision["tool"] == "answer" {
            let answer = json!({"answer":decision["summary"],"evidence_ids":decision["evidence_ids"],"llm_used":true,
                "model":response["provider"]["model"],"response_model":response["provider"]["response_model"],
                "tokens":if unknown==0{json!(tokens)}else{Value::Null},"reported_tokens":tokens,"provider_calls":round,
                 "snapshot_at":snapshot_at,"research_sources":research::sources(&io)?,"research_hashes":request["snapshot_hashes"].as_object().map(|hashes|hashes.iter().filter(|(name,_)|research::is_key(name)).map(|(name,sha)|(name.clone(),sha.clone())).collect::<serde_json::Map<_,_>>())});
            // Main-agent messages live outside the experiment's sealed event/artifact history.
            let mut full = answer.clone();
            full["trace"] = json!(trace);
            full["final_request"] = request.clone();
            full["final_response"] = response.clone();
            worker::save(&io.join("conversation.json"), &full)?;
            app.store
                .answer_message(message_id, "answered", Some(&answer))?;
            return Ok(());
        } else {
            consecutive_errors = 0;
            let result = if matches!(
                decision["tool"].as_str(),
                Some("search_literature" | "open_paper")
            ) {
                research::execute(
                    app,
                    &io,
                    decision["tool"].as_str().unwrap_or_default(),
                    &decision["arguments"],
                    true,
                )
                .await
            } else {
                inspect_evidence(&io, &decision["arguments"])
            };
            match result {
                Ok(v) => json!({"ok":true,"result":v}),
                Err(e) => json!({"ok":false,"tool_error":e.to_string()}),
            }
        };
        trace.push(json!({"request":request,"response":response,"observation":observation}));
        history.push(json!({"decision":decision,"observation":short(&observation,12_000)}));
        request["last_observation"] = observation.clone();
        worker::save(
            &io.join("conversation.json"),
            &json!({"snapshot_at":snapshot_at,"turns":trace}),
        )?;
        if consecutive_errors >= 3 {
            bail!("Main agent provider failed: {}", response["error"]);
        }
    }
    bail!("Main agent could not answer within four read-only turns")
}
pub fn check_user_message(message: &str) -> Result<()> {
    ensure!(
        (1..=2000).contains(&message.trim().chars().count()),
        "Message must contain 1–2000 characters"
    );
    let normalized = message.to_lowercase();
    for phrase in [
        "patient record",
        "medical record",
        "my genome",
        "my dna",
        "my genetic test",
        "genetic test result",
        "genotype",
        "patient sample",
        "เวชระเบียน",
        "ผลตรวจพันธุกรรม",
    ] {
        ensure!(
            !normalized.contains(phrase),
            "Patient records and personal genetic information are not accepted"
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use tokio::sync::Semaphore;

    fn fixture() -> (tempfile::TempDir, App, String, AgentState) {
        let root = tempfile::tempdir().unwrap();
        let id = Uuid::new_v4().to_string();
        let dir = root.path().join("runtime/runs").join(&id);
        fs::create_dir_all(&dir).unwrap();
        let plan = json!({"question":"Which synthetic asthma effects replicate?","mode":"live",
            "execution":"planner_workers_v1","llm_model":"test-model"});
        let sha = worker::save(&dir.join("plan.json"), &plan).unwrap();
        let store = crate::store::Store(root.path().join("runtime/test.sqlite3"));
        store.init().unwrap();
        store.create(&id, &plan, &sha).unwrap();
        store.approve(&id).unwrap();
        let app = App {
            root: Arc::new(root.path().to_path_buf()),
            store,
            slots: Arc::new(Semaphore::new(2)),
            chat_slots: Arc::new(Semaphore::new(2)),
            literature_slots: Arc::new(Semaphore::new(1)),
            feedback: crate::feedback::Service::new(None).unwrap(),
        };
        (root, app, id, AgentState::new("test-model".into()))
    }
    fn decision(name: &str, args: Value) -> Value {
        json!({"tool":name,"arguments":args,"summary":"Choose the next authorized action",
            "plan":[{"task":"Inspect and verify the evidence","status":"in_progress"}],"evidence_ids":[]})
    }
    #[test]
    fn actions_cannot_expand_role_or_evidence_authority() {
        let (_root, app, id, state) = fixture();
        let tools = planner_tools(&state, &directory(&app, &id));
        for action in [
            decision("replicate", json!({})),
            decision("shell", json!({"command":"whoami"})),
            decision("finish", json!({"verified":true})),
            decision(
                "inspect_evidence",
                json!({"artifact":"../holdout_data.json"}),
            ),
        ] {
            assert!(validate_action(&action, &tools, &[]).is_err());
        }
        let mut forged = decision("finish", json!({}));
        forged["evidence_ids"] = json!(["invented.json"]);
        assert!(validate_action(&forged, &tools, &[]).is_err());
        assert!(validate_action(&decision("finish", json!({})), &tools, &[]).is_ok());
        assert!(completion_checks(&app, &id, &state).is_err());
        assert!(!app.store.get(&id).unwrap().unwrap().holdout_used);
    }
    #[test]
    fn adapter_feedback_reports_the_actual_schema_error() {
        let error = "worker_done takes no arguments; provide the response in summary";
        let response = json!({"decision":null,"validation_error":error});
        assert_eq!(
            action_rejection(&response, &[], &[]).unwrap()["action_rejected"],
            error
        );
        let response = json!({"decision":decision("shell",json!({})),"validation_error":null});
        assert!(action_rejection(&response, &[], &[]).is_some());
    }
    #[test]
    fn provider_retries_have_bounded_delays_without_extra_attempts() {
        assert_eq!(provider_retry_delay(0), Duration::ZERO);
        assert_eq!(provider_retry_delay(1), Duration::from_secs(2));
        assert_eq!(provider_retry_delay(2), Duration::from_secs(6));
        assert_eq!(provider_retry_delay(3), Duration::ZERO);
    }
    #[test]
    fn prompt_context_keeps_evidence_without_repeating_full_worker_sessions() {
        let (_root, app, id, mut state) = fixture();
        let mut session = Session::new(
            "worker-1".into(),
            "worker",
            Some("analysis".into()),
            "Calculate discovery".into(),
        );
        session.plan = vec![json!({"task":"Calculate discovery","status":"completed"})];
        session.last_observation =
            json!({"ok":true,"result":{"artifact":"discovery.json","evidence":{"samples":80}}});
        session.history.push(json!({"round":1,"decision":decision("discover",json!({})),"observation":session.last_observation}));
        let stored_history = session.history.clone();
        state.workers.push(session);
        let worker = context(&app, &id, &state, Some(0), &[]).unwrap();
        assert_eq!(
            worker["last_observation"]["result"]["evidence"]["samples"],
            80
        );
        assert_eq!(worker["session_history"][0]["decision"]["tool"], "discover");
        assert_eq!(
            worker["session_history"][0]["observation"]["see"],
            "last_observation"
        );
        assert!(
            worker["session_history"][0]["decision"]
                .get("plan")
                .is_none()
        );
        assert!(worker["workers"].as_array().unwrap().is_empty());
        assert_eq!(state.workers[0].history, stored_history);
        let planner = context(&app, &id, &state, None, &[]).unwrap();
        assert_eq!(planner["workers"][0]["kind"], "analysis");
        assert_eq!(
            planner["workers"][0]["last_observation"]["result"]["evidence"]["samples"],
            80
        );
        assert!(planner["workers"][0].get("plan").is_none());
    }
    #[tokio::test]
    async fn dispatch_rejects_early_wrong_role_and_duplicate_operations() {
        let (_root, app, id, mut state) = fixture();
        state.workers.push(Session::new(
            "worker-1".into(),
            "worker",
            Some("analysis".into()),
            "Inspect discovery".into(),
        ));
        assert!(
            execute_worker(
                &app,
                &id,
                &mut state,
                0,
                &decision("discover", json!({})),
                &json!({})
            )
            .await
            .is_err()
        );
        assert!(
            execute_worker(
                &app,
                &id,
                &mut state,
                0,
                &decision("replicate", json!({})),
                &json!({})
            )
            .await
            .is_err()
        );
        let dir = directory(&app, &id);
        worker::save(&dir.join("qc.json"), &json!({"passed":true})).unwrap();
        worker::save(&dir.join("discovery.json"), &json!({"rows":[]})).unwrap();
        assert!(
            execute_worker(
                &app,
                &id,
                &mut state,
                0,
                &decision("discover", json!({})),
                &json!({})
            )
            .await
            .is_err()
        );
        assert!(!app.store.get(&id).unwrap().unwrap().holdout_used);
    }
    #[test]
    fn completion_rechecks_artifact_hashes_and_user_controls() {
        let (_root, app, id, mut state) = fixture();
        let dir = directory(&app, &id);
        worker::save(&dir.join("qc.json"), &json!({"passed":true})).unwrap();
        freeze_artifacts(&dir, &mut state, &["qc.json"]).unwrap();
        verify_frozen(&app, &id, &state).unwrap();
        worker::save(&dir.join("qc.json"), &json!({"passed":false})).unwrap();
        assert!(verify_frozen(&app, &id, &state).is_err());
        app.store.request_stop(&id).unwrap();
        assert!(
            interruption(&app, &id, &state, Instant::now())
                .unwrap()
                .unwrap()
                .contains("user")
        );
    }
    #[test]
    fn budget_controls_stop_even_if_usage_is_missing() {
        let (_root, app, id, mut state) = fixture();
        state.provider_tokens = TOKEN_BUDGET;
        assert!(
            interruption(&app, &id, &state, Instant::now())
                .unwrap()
                .is_some()
        );
        state.provider_tokens = 0;
        state.consecutive_provider_errors = 3;
        assert!(
            interruption(&app, &id, &state, Instant::now())
                .unwrap()
                .is_some()
        );
        state.consecutive_provider_errors = 0;
        assert!(
            interruption(&app, &id, &state, Instant::now() - ELAPSED)
                .unwrap()
                .is_some()
        );
    }
    #[test]
    fn main_agent_reads_frozen_question_bytes_outside_the_run() {
        let (_root, app, id, state) = fixture();
        save_state(&app, &id, &state).unwrap();
        let dir = directory(&app, &id);
        worker::save(&dir.join("qc.json"), &json!({"passed":true,"samples":80})).unwrap();
        let io = app.root.join("runtime/chats/question-1");
        fs::create_dir_all(&io).unwrap();
        let snapshot = main_snapshot(&app, &id, "What has been verified?", &io).unwrap();
        worker::save(&dir.join("qc.json"), &json!({"passed":false})).unwrap();
        let inspected = inspect_evidence(&io, &json!({"artifact":"qc.json"})).unwrap();
        assert_eq!(inspected["evidence"]["samples"], 80);
        assert_eq!(inspected["evidence"]["passed"], true);
        gates::verify_file(
            &io.join("qc.json"),
            snapshot["snapshot_hashes"]["qc.json"].as_str().unwrap(),
        )
        .unwrap();
        assert!(inspect_evidence(&io, &json!({"artifact":"holdout_data.json"})).is_err());
    }
}
