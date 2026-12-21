mod agent;
mod feedback;
mod gates;
mod helper;
mod investigation;
mod investigation_activity;
mod investigation_medical;
mod investigation_model;
mod investigation_store;
mod investigation_tools;
mod literature;
mod provider;
mod research;
mod store;
mod worker;

use anyhow::{Context, Result};
use axum::{
    Json, Router,
    extract::{Path, State},
    http::{HeaderValue, StatusCode, header},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{Cursor, Write},
    path::PathBuf,
    sync::Arc,
};
use tokio::sync::Semaphore;
use tower_http::{
    limit::RequestBodyLimitLayer, services::ServeDir, set_header::SetResponseHeaderLayer,
};
use uuid::Uuid;
use zip::{ZipWriter, write::SimpleFileOptions};

#[derive(Clone)]
struct App {
    root: Arc<PathBuf>,
    store: store::Store,
    slots: Arc<Semaphore>,
    literature_slots: Arc<Semaphore>,
    chat_slots: Arc<Semaphore>,
    feedback: feedback::Service,
}
struct ApiError(StatusCode, String);
impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.0, Json(json!({"error":self.1}))).into_response()
    }
}
impl From<anyhow::Error> for ApiError {
    fn from(e: anyhow::Error) -> Self {
        tracing::error!(error=%e,"request failed");
        Self(
            StatusCode::INTERNAL_SERVER_ERROR,
            "Request failed; inspect local server logs.".into(),
        )
    }
}
impl From<std::io::Error> for ApiError {
    fn from(e: std::io::Error) -> Self {
        Self::from(anyhow::Error::from(e))
    }
}
impl From<serde_json::Error> for ApiError {
    fn from(e: serde_json::Error) -> Self {
        Self::from(anyhow::Error::from(e))
    }
}
impl From<zip::result::ZipError> for ApiError {
    fn from(e: zip::result::ZipError) -> Self {
        Self::from(anyhow::Error::from(e))
    }
}
type ApiResult<T> = std::result::Result<T, ApiError>;

fn run_directory(app: &App, id: &str) -> ApiResult<PathBuf> {
    Uuid::parse_str(id).map_err(|_| ApiError(StatusCode::BAD_REQUEST, "Invalid run ID".into()))?;
    Ok(app.root.join("runtime/runs").join(id))
}
fn require_run(app: &App, id: &str) -> ApiResult<store::Run> {
    app.store
        .get(id)?
        .ok_or(ApiError(StatusCode::NOT_FOUND, "Run not found".into()))
}
fn read_optional(path: PathBuf) -> Result<Option<Value>> {
    if path.exists() {
        Ok(Some(serde_json::from_slice(&fs::read(path)?)?))
    } else {
        Ok(None)
    }
}
async fn system(State(app): State<App>) -> Json<Value> {
    let provider = provider::settings();
    let configured = provider.configured();
    Json(
        json!({"name":"GENESIS MED","version":"0.2.0","engine":"Rust + Python / general literature research",
        "llm_configured":configured,
        "llm_model":if configured {provider.model} else {None},
        "llm_api":provider.api,
        "data_source":"public_literature","python_available":app.root.join(".venv/bin/python").exists(),
        "capabilities":investigation::capabilities(),"optional_extension":{"path":"/legacy.html","data_source":"synthetic","engine":"SciPy OLS; not limma"},
        "limitations":["Research and learning only","Bounded search; semantic entailment and novelty require review","Local single-workspace app; no authenticated identity"]}),
    )
}
async fn runs(State(app): State<App>) -> ApiResult<Json<Value>> {
    Ok(Json(json!({"runs":app.store.list()?})))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct NewRun {
    question: String,
    scenario: String,
    seed: u32,
    mode: String,
}

async fn create(
    State(app): State<App>,
    Json(input): Json<NewRun>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    gates::validate_question(&input.question)
        .map_err(|e| ApiError(StatusCode::UNPROCESSABLE_ENTITY, e.to_string()))?;
    if ![
        "signal",
        "null",
        "confounded",
        "overlap",
        "label_conflict",
        "reversal",
    ]
    .contains(&input.scenario.as_str())
        || !["offline", "live"].contains(&input.mode.as_str())
    {
        return Err(ApiError(
            StatusCode::UNPROCESSABLE_ENTITY,
            "Unknown scenario or execution mode".into(),
        ));
    }
    let provider = provider::settings();
    if input.mode == "live" && !provider.configured() {
        return Err(ApiError(
            StatusCode::UNPROCESSABLE_ENTITY,
            "Live AI needs a server-side provider configuration. Set NVIDIA_API_KEY or configure a compatible provider.".into(),
        ));
    }
    let id = Uuid::new_v4().to_string();
    let plan = json!({"schema_version":2,"question":input.question.trim(),"scenario":input.scenario,
        "seed":input.seed,"mode":input.mode,"source":"synthetic","contrast":"asthma - control",
        "execution":if input.mode == "live" {"planner_workers_v1"} else {"offline_rules_v1"},
        "agent_limits":if input.mode == "live" {agent::limits()} else {Value::Null},
        "method":"OLS / Student t / BH","covariates":["age","sex","batch"],
        "fdr":0.05,"min_effect":0.5,"min_stability":0.8,"bootstrap_iterations":200,
        "max_candidates":10,"enrichment_permutations":200,"tool_timeout_seconds":90,
        "llm_model":if input.mode == "live" {provider.model} else {None},
        "llm_api":if input.mode == "live" {Some(provider.api)} else {None},
        "notice":"Synthetic data only. Research education; no diagnosis or treatment."});
    let bytes = serde_json::to_vec(&plan)?;
    let sha = gates::hash(&bytes);
    let dir = run_directory(&app, &id)?;
    fs::create_dir_all(&dir)?;
    fs::write(dir.join("plan.json"), bytes)?;
    app.store.create(&id, &plan, &sha)?;
    Ok((
        StatusCode::CREATED,
        Json(json!({"run":require_run(&app,&id)?})),
    ))
}

async fn detail(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    let dir = run_directory(&app, &id)?;
    let run = require_run(&app, &id)?;
    if let Some(expected) = run
        .result
        .as_ref()
        .and_then(|r| r["sealed_manifest_sha256"].as_str())
    {
        worker::verify_seal(&dir, expected)
            .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    }
    // Raw matrices are released only in terminal evidence bundles, never in this view.
    let complete = run.status == "completed";
    Ok(Json(json!({"run":run,"events":app.store.events(&id)?,
        "manifest":read_optional(dir.join("manifest.json"))?.map(|mut m|{
            for role in ["discovery","holdout"] {m[role].as_object_mut().map(|o|o.remove("subject_ids"));}m}),
        "discovery":if complete {read_optional(dir.join("discovery.json"))?} else {None},
        "registry":if complete {read_optional(dir.join("registry.json"))?} else {None},
        "replication":if complete {read_optional(dir.join("replication.json"))?} else {None},
        "review":read_optional(dir.join("review.json"))?,"planning":read_optional(dir.join("planning.json"))?,
        "agent":read_optional(dir.join("agent_state.json"))?.map(agent::public_state),
        "research_sources":research::sources(&dir)?,
        "messages":app.store.messages(&id)?,"stop_requested":app.store.stop_requested(&id)?})))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct NewMessage {
    kind: String,
    text: String,
}

async fn message(
    State(app): State<App>,
    Path(id): Path<String>,
    Json(input): Json<NewMessage>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    run_directory(&app, &id)?;
    let run = require_run(&app, &id)?;
    if run.plan["execution"] != "planner_workers_v1" || run.status == "awaiting_approval" {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Agent conversation is available after approving a live agent run.".into(),
        ));
    }
    if !["question", "steer"].contains(&input.kind.as_str()) {
        return Err(ApiError(
            StatusCode::UNPROCESSABLE_ENTITY,
            "Choose question or steer.".into(),
        ));
    }
    let text = input.text.trim().to_string();
    agent::check_user_message(&text)
        .map_err(|e| ApiError(StatusCode::UNPROCESSABLE_ENTITY, e.to_string()))?;
    let permit = if input.kind == "question" {
        Some(app.chat_slots.clone().try_acquire_owned().map_err(|_| {
            ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "Two questions are already being answered.".into(),
            )
        })?)
    } else {
        None
    };
    let message_id = Uuid::new_v4().to_string();
    app.store
        .add_message(&id, &message_id, &input.kind, &text)
        .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    if input.kind == "question" {
        let returned = message_id.clone();
        tokio::spawn(async move {
            let _permit = permit;
            if let Err(error) = agent::answer_question(&app, &id, &message_id, &text).await {
                tracing::error!(run=%id,error=%error,"main agent question failed");
                let _ = app.store.answer_message(
                    &message_id,
                    "failed",
                    Some(&json!({"error":error.to_string()})),
                );
            }
        });
        return Ok((
            StatusCode::ACCEPTED,
            Json(json!({"id":returned,"status":"queued"})),
        ));
    }
    Ok((
        StatusCode::ACCEPTED,
        Json(json!({"id":message_id,"status":"queued"})),
    ))
}

async fn stop_agent(
    State(app): State<App>,
    Path(id): Path<String>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    run_directory(&app, &id)?;
    let run = require_run(&app, &id)?;
    if run.plan["execution"] != "planner_workers_v1" {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Stop is available for model-driven agent runs.".into(),
        ));
    }
    app.store
        .request_stop(&id)
        .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    Ok((
        StatusCode::ACCEPTED,
        Json(
            json!({"stop_requested":true,"message":"Stopping at the next tool boundary. An in-flight bounded call may finish."}),
        ),
    ))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Approval {
    plan_sha256: String,
}
async fn approve(
    State(app): State<App>,
    Path(id): Path<String>,
    Json(input): Json<Approval>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    let dir = run_directory(&app, &id)?;
    let run = require_run(&app, &id)?;
    if run.status != "awaiting_approval" {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Run already approved, completed, or unavailable".into(),
        ));
    }
    if input.plan_sha256 != run.plan_sha256 {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Plan hash mismatch. Review the current plan.".into(),
        ));
    }
    gates::verify_file(&dir.join("plan.json"), &run.plan_sha256)
        .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    let permit = app.slots.clone().try_acquire_owned().map_err(|_| {
        ApiError(
            StatusCode::TOO_MANY_REQUESTS,
            "Two experiments are already running. Try again when one finishes.".into(),
        )
    })?;
    app.store
        .approve(&id)
        .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    let returned = id.clone();
    tokio::spawn(async move {
        let _permit = permit;
        if let Err(e) = worker::pipeline(&app, &id).await {
            tracing::error!(run=%id,error=%e,"scientific run failed");
            let msg = e.to_string();
            let blocked = [
                "cohort_overlap",
                "confounded_design",
                "label_conflict",
                "insufficient_samples",
                "independence_unverified",
                "incompatible",
            ]
            .iter()
            .any(|c| msg.contains(c));
            let _ = app.store.event(
                &id,
                "report",
                "VALIDATOR",
                if blocked {
                    "Data gate blocked this experiment; tag a human"
                } else {
                    "Tool or evidence verification failed"
                },
                json!({"reason":msg}),
            );
            let _ = app.store.finish(
                &id,
                if blocked { "blocked" } else { "failed" },
                None,
                Some(&msg),
            );
        }
    });
    Ok((
        StatusCode::ACCEPTED,
        Json(json!({"id":returned,"status":"running"})),
    ))
}

const ARTIFACTS: &[&str] = &[
    "plan.json",
    "planning.json",
    "manifest.json",
    "discovery_data.json",
    "holdout_data.json",
    "discovery.json",
    "review.json",
    "registry.json",
    "replication.json",
    "environment.json",
    "verification.json",
    "references.json",
    "gene_sets.json",
    "code_snapshot.json",
    "sealed_artifacts.json",
    "tool_advise.json",
    "tool_prepare.json",
    "tool_discover.json",
    "tool_review.json",
    "tool_replicate.json",
    "qc.json",
    "agent_state.json",
    "agent_trace.json",
    "agent_readiness.json",
    "tool_audit.json",
    "tool_review-rules.json",
];

fn export_files(app: &App, id: &str) -> Result<Vec<(String, Vec<u8>)>> {
    let dir = app.root.join("runtime/runs").join(id);
    let run = app.store.get(id)?.context("Run not found")?;
    anyhow::ensure!(
        ["completed", "blocked", "failed", "stopped"].contains(&run.status.as_str()),
        "Wait until the run finishes before exporting"
    );
    gates::verify_file(&dir.join("plan.json"), &run.plan_sha256)?;
    if let Some(ref sha) = run.registry_sha256 {
        gates::verify_file(&dir.join("registry.json"), sha)?;
    }
    if let Some(expected) = run
        .result
        .as_ref()
        .and_then(|r| r["sealed_manifest_sha256"].as_str())
    {
        worker::verify_seal(&dir, expected)?;
    }
    let mut files = vec![];
    for name in ARTIFACTS {
        if dir.join(name).is_file() {
            files.push((name.to_string(), fs::read(dir.join(name))?));
        }
    }
    for name in research::names(&dir) {
        files.push((name.clone(), fs::read(dir.join(name))?));
    }
    files.push((
        "events.json".into(),
        serde_json::to_vec_pretty(&app.store.events(id)?)?,
    ));
    files.push(("run.json".into(), serde_json::to_vec_pretty(&run)?));
    if run.plan["execution"] == "planner_workers_v1" {
        files.push((
            "agent_messages.json".into(),
            serde_json::to_vec_pretty(&app.store.messages(id)?)?,
        ));
        let mut conversations = serde_json::Map::new();
        for message in app.store.messages(id)? {
            Uuid::parse_str(&message.id)?;
            let path = app
                .root
                .join("runtime/chats")
                .join(id)
                .join(&message.id)
                .join("conversation.json");
            if path.is_file() {
                let mut conversation = worker::read(&path)?;
                if let Some(hashes) = message
                    .response
                    .as_ref()
                    .and_then(|r| r["research_hashes"].as_object())
                {
                    for (name, sha) in hashes {
                        anyhow::ensure!(
                            research::is_key(name),
                            "Invalid question research artifact"
                        );
                        gates::verify_file(
                            &path.parent().context("Missing chat directory")?.join(name),
                            sha.as_str().context("Invalid research hash")?,
                        )?;
                    }
                }
                conversation["research_artifacts"] =
                    research::artifacts(path.parent().context("Missing chat directory")?)?;
                conversations.insert(message.id, conversation);
            }
        }
        files.push((
            "agent_conversations.json".into(),
            serde_json::to_vec_pretty(&conversations)?,
        ));
    }
    files.push(("report.md".into(), worker::report(&run).into_bytes()));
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
async fn bundle(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Response> {
    run_directory(&app, &id)?;
    require_run(&app, &id)?;
    let files =
        export_files(&app, &id).map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
    for (name, bytes) in files {
        zip.start_file(
            name,
            SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated),
        )?;
        zip.write_all(&bytes)?;
    }
    let bytes = zip.finish()?.into_inner();
    Ok((
        [
            (header::CONTENT_TYPE, "application/zip".into()),
            (
                header::CONTENT_DISPOSITION,
                format!("attachment; filename=genesis-{id}.zip"),
            ),
        ],
        bytes,
    )
        .into_response())
}
async fn report(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Response> {
    let dir = run_directory(&app, &id)?;
    let run = require_run(&app, &id)?;
    if !["completed", "blocked", "failed", "stopped"].contains(&run.status.as_str()) {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Report available after execution".into(),
        ));
    }
    gates::verify_file(&dir.join("plan.json"), &run.plan_sha256)
        .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    if let Some(expected) = run
        .result
        .as_ref()
        .and_then(|r| r["sealed_manifest_sha256"].as_str())
    {
        worker::verify_seal(&dir, expected)
            .map_err(|e| ApiError(StatusCode::CONFLICT, e.to_string()))?;
    }
    Ok((
        [
            (header::CONTENT_TYPE, "text/markdown; charset=utf-8"),
            (
                header::CONTENT_DISPOSITION,
                "attachment; filename=genesis-report.md",
            ),
        ],
        worker::report(&run),
    )
        .into_response())
}
async fn references(State(app): State<App>) -> ApiResult<Json<Value>> {
    Ok(Json(serde_json::from_slice(&fs::read(
        app.root.join("config/references.json"),
    )?)?))
}

#[derive(Clone)]
struct Access {
    origin: String,
    digest: String,
}

impl Access {
    fn load(host: &str) -> Result<Option<Self>> {
        use base64::{Engine, engine::general_purpose::STANDARD};
        if matches!(host, "localhost" | "127.0.0.1" | "[::1]")
            && env::var_os("GENESIS_PUBLIC_ORIGIN").is_none()
            && env::var_os("GENESIS_ACCESS_PASSWORD").is_none()
        {
            return Ok(None);
        }
        let origin = env::var("GENESIS_PUBLIC_ORIGIN")
            .context("GENESIS_PUBLIC_ORIGIN must be set to the exact HTTPS site origin")?;
        let url = reqwest::Url::parse(&origin)?;
        anyhow::ensure!(
            url.scheme() == "https" && url.origin().ascii_serialization() == origin,
            "Use an HTTPS frontend origin without a trailing slash"
        );
        let password = env::var("GENESIS_ACCESS_PASSWORD").context(
            "GENESIS_ACCESS_PASSWORD must be set to enable the required hosted Basic Auth gate",
        )?;
        anyhow::ensure!(
            password.len() >= 24 && password.bytes().all(|b| b.is_ascii_graphic()),
            "Use a random password of at least 24 printable ASCII characters without spaces"
        );
        let token = STANDARD.encode(format!("openquest:{password}"));
        Ok(Some(Self {
            origin,
            digest: gates::hash(format!("Basic {token}").as_bytes()),
        }))
    }
}

async fn origin_guard(
    State(access): State<Option<Access>>,
    request: axum::extract::Request,
    next: Next,
) -> Response {
    use subtle::ConstantTimeEq;
    let headers = request.headers();
    if let Some(policy) = &access {
        let authorized = headers.get(header::AUTHORIZATION).is_some_and(|value| {
            gates::hash(value.as_bytes())
                .as_bytes()
                .ct_eq(policy.digest.as_bytes())
                .into()
        });
        if !authorized {
            return (
                StatusCode::UNAUTHORIZED,
                [(header::WWW_AUTHENTICATE, "Basic realm=\"OpenQuest\"")],
            )
                .into_response();
        }
    }
    if request.method() != axum::http::Method::GET && request.method() != axum::http::Method::HEAD {
        if let Some(policy) = &access {
            if headers.get(header::ORIGIN).and_then(|v| v.to_str().ok()) != Some(&policy.origin) {
                return StatusCode::FORBIDDEN.into_response();
            }
        } else if let Some(origin) = headers.get(header::ORIGIN).and_then(|v| v.to_str().ok()) {
            let host = headers
                .get(header::HOST)
                .and_then(|v| v.to_str().ok())
                .unwrap_or("");
            if origin != format!("http://{host}") && origin != format!("https://{host}") {
                return (
                    StatusCode::FORBIDDEN,
                    Json(json!({"error":"Cross-origin writes are not allowed"})),
                )
                    .into_response();
            }
        }
        if headers
            .get("sec-fetch-site")
            .is_some_and(|v| v == "cross-site")
        {
            return StatusCode::FORBIDDEN.into_response();
        }
    }
    next.run(request).await
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(env::var("RUST_LOG").unwrap_or_else(|_| "genesis_api=info".into()))
        .init();
    let host = env::var("GENESIS_HOST").unwrap_or_else(|_| "127.0.0.1".into());
    let access = Access::load(&host)?;
    let root = PathBuf::from(
        env::var("GENESIS_ROOT")
            .unwrap_or_else(|_| env!("CARGO_MANIFEST_DIR").to_string() + "/../.."),
    )
    .canonicalize()?;
    fs::create_dir_all(root.join("runtime/runs"))?;
    let store = store::Store(root.join("runtime/genesis.sqlite3"));
    store.init()?;
    store.init_investigations()?;
    let app = App {
        root: Arc::new(root.clone()),
        store,
        slots: Arc::new(Semaphore::new(2)),
        literature_slots: Arc::new(Semaphore::new(1)),
        chat_slots: Arc::new(Semaphore::new(2)),
        feedback: feedback::Service::new(env::var("GENESIS_DISCORD_WEBHOOK_URL").ok().as_deref())?,
    };
    helper::init(&app)?;
    feedback::init(&app)?;
    let router=Router::new().route("/api/system",get(system)).route("/api/runs",get(runs).post(create))
        .route("/api/helper/config",get(helper::config))
        .route("/api/helper/answers",post(helper::answer))
        .route("/api/helper/answers/{id}",get(helper::detail))
        .route("/api/feedback/config",get(feedback::config))
        .route("/api/feedback",post(feedback::submit))
        .route("/api/feedback/{id}",get(feedback::detail))
        .route("/api/investigations",get(investigation::list).post(investigation::create))
        .route("/api/investigations/{id}",get(investigation::detail))
        .route("/api/investigations/{id}/history",get(investigation::history))
        .route("/api/investigations/{id}/start",post(investigation::start))
        .route("/api/investigations/{id}/steer",post(investigation::steer))
        .route("/api/investigations/{id}/stop",post(investigation::stop))
        .route("/api/investigations/{id}/recover",post(investigation::recover))
        .route("/api/investigations/{id}/activity",get(investigation_activity::poll))
        .route("/api/investigations/{id}/events",get(investigation_activity::events))
        .route("/api/investigations/{id}/bundle",get(investigation::bundle))
        .route("/api/investigations/{id}/report",get(investigation::report))
        .route("/api/runs/{id}",get(detail)).route("/api/runs/{id}/approve",post(approve))
        .route("/api/runs/{id}/messages",post(message)).route("/api/runs/{id}/stop",post(stop_agent))
        .route("/api/runs/{id}/bundle",get(bundle)).route("/api/runs/{id}/report",get(report))
        .route("/api/literature/plan",post(literature::plan))
        .route("/api/literature/searches",get(literature::list).post(literature::create))
        .route("/api/literature/searches/{id}",get(literature::detail))
        .route("/api/literature/searches/{id}/download",get(literature::download))
        .route("/api/literature/example",get(literature::example))
        .route("/api/references",get(references)).fallback_service(ServeDir::new(root.join("web")).append_index_html_on_directories(true))
        .layer(RequestBodyLimitLayer::new(512*1024))
        // A 100-section report can exceed the ordinary request cap. Keep the larger
        // envelope on typed actions only; per-field and section bounds still apply.
        .merge(Router::new().route("/api/investigations/{id}/actions",post(investigation::action)
            .layer(axum::extract::DefaultBodyLimit::max(16*1024*1024)))
            .layer(RequestBodyLimitLayer::new(16*1024*1024)))
        .layer(middleware::from_fn_with_state(access, origin_guard))
        .layer(SetResponseHeaderLayer::if_not_present(header::CONTENT_SECURITY_POLICY,HeaderValue::from_static("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")))
        .layer(SetResponseHeaderLayer::if_not_present(header::X_CONTENT_TYPE_OPTIONS,HeaderValue::from_static("nosniff")))
        .layer(SetResponseHeaderLayer::if_not_present(header::CACHE_CONTROL,HeaderValue::from_static("no-store")))
        .with_state(app);
    let port = env::var("GENESIS_PORT")
        .or_else(|_| env::var("PORT"))
        .unwrap_or_else(|_| "8787".into());
    let listener = tokio::net::TcpListener::bind(format!("{host}:{port}")).await?;
    tracing::info!(url=%format!("http://{host}:{port}"),"GENESIS MED ready");
    axum::serve(listener, router)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn approval_conflict_precedes_capacity_and_preserves_pending_runs() -> Result<()> {
        let root = env::temp_dir()
            .join("opencode")
            .join(format!("genesis-approval-{}", Uuid::new_v4()));
        let id = Uuid::new_v4().to_string();
        let dir = root.join("runtime/runs").join(&id);
        fs::create_dir_all(&dir)?;
        let store = store::Store(root.join("runtime/genesis.sqlite3"));
        store.init()?;
        let plan = json!({"source":"synthetic"});
        let bytes = serde_json::to_vec(&plan)?;
        let sha = gates::hash(&bytes);
        fs::write(dir.join("plan.json"), bytes)?;
        store.create(&id, &plan, &sha)?;
        let app = App {
            root: Arc::new(root.clone()),
            store,
            slots: Arc::new(Semaphore::new(0)),
            literature_slots: Arc::new(Semaphore::new(1)),
            chat_slots: Arc::new(Semaphore::new(2)),
            feedback: feedback::Service::new(None)?,
        };

        let request = || Approval {
            plan_sha256: sha.clone(),
        };
        let pending = approve(State(app.clone()), Path(id.clone()), Json(request())).await;
        assert!(matches!(
            pending,
            Err(ApiError(StatusCode::TOO_MANY_REQUESTS, _))
        ));
        assert_eq!(
            app.store.get(&id)?.context("Pending run missing")?.status,
            "awaiting_approval"
        );
        app.store.approve(&id)?;
        let duplicate = approve(State(app.clone()), Path(id.clone()), Json(request())).await;
        assert!(matches!(duplicate, Err(ApiError(StatusCode::CONFLICT, _))));
        assert!(
            !app.store
                .get(&id)?
                .context("Approved run missing")?
                .holdout_used
        );
        fs::remove_dir_all(root)?;
        Ok(())
    }
}
