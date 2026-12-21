use crate::{ApiError, ApiResult, App, gates, store};
use anyhow::{Context, Result, ensure};
use axum::{
    Json,
    extract::{Path, State},
    http::{StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, path::PathBuf, process::Stdio, time::Duration};
use tokio::{io::AsyncWriteExt, process::Command};
use uuid::Uuid;

fn directory(app: &App, id: &str) -> ApiResult<PathBuf> {
    Uuid::parse_str(id)
        .map_err(|_| ApiError(StatusCode::BAD_REQUEST, "Invalid search ID".into()))?;
    Ok(app.root.join("runtime/literature").join(id))
}

pub(crate) async fn worker(
    app: &App,
    command: &str,
    dir: &std::path::Path,
    input: Option<&Value>,
) -> Result<Value> {
    let mut process = Command::new(app.root.join(".venv/bin/python"));
    process
        .arg("-m")
        .arg("genesis_science.cli")
        .arg(command)
        .arg("--directory")
        .arg(dir)
        .current_dir(&*app.root)
        .env_remove("GENESIS_ACCESS_PASSWORD")
        .env_remove("GENESIS_DISCORD_WEBHOOK_URL")
        .kill_on_drop(true)
        .env_remove("GENESIS_LLM_API_KEY")
        .env_remove("NVIDIA_API_KEY")
        .env_remove("OPENALEX_API_KEY")
        .env_remove("SEMANTIC_SCHOLAR_API_KEY")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if command.starts_with("research-") {
        for key in [
            "NCBI_CONTACT_EMAIL",
            "CROSSREF_CONTACT_EMAIL",
            "NCBI_API_KEY",
        ] {
            process.env_remove(key);
        }
    }
    let mut child = process.spawn()?;
    if let Some(value) = input {
        child
            .stdin
            .take()
            .context("Worker input unavailable")?
            .write_all(&serde_json::to_vec(value)?)
            .await?;
    } else {
        drop(child.stdin.take());
    }
    let output = tokio::time::timeout(Duration::from_secs(70), child.wait_with_output())
        .await
        .context("Literature worker deadline exceeded")??;
    ensure!(output.status.success(), "Literature worker failed");
    ensure!(
        output.stdout.len() < 12_000_000,
        "Literature response exceeded its budget"
    );
    let response: Value = serde_json::from_slice(&output.stdout)?;
    ensure!(
        response["ok"] == true,
        "Literature worker returned an invalid response"
    );
    Ok(response["result"].clone())
}

pub async fn plan(State(app): State<App>, Json(input): Json<Value>) -> ApiResult<Json<Value>> {
    let _permit = app
        .literature_slots
        .clone()
        .try_acquire_owned()
        .map_err(|_| {
            ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "A literature job is running. Try again when it finishes.".into(),
            )
        })?;
    let result = worker(&app, "literature-plan", &app.root, Some(&input))
        .await
        .map_err(|_| {
            ApiError(
                StatusCode::UNPROCESSABLE_ENTITY,
                "Invalid literature concepts, filters or limits. Use general research terms only."
                    .into(),
            )
        })?;
    Ok(Json(result))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NewSearch {
    plan: Value,
    plan_sha256: String,
}

pub async fn create(
    State(app): State<App>,
    Json(input): Json<NewSearch>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    let permit = app
        .literature_slots
        .clone()
        .try_acquire_owned()
        .map_err(|_| {
            ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "A literature search is already running.".into(),
            )
        })?;
    let reviewed = worker(&app, "literature-plan", &app.root, Some(&input.plan))
        .await
        .map_err(|_| {
            ApiError(
                StatusCode::UNPROCESSABLE_ENTITY,
                "Invalid literature plan".into(),
            )
        })?;
    if reviewed["plan_sha256"] != input.plan_sha256 {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "The search plan changed. Preview the queries again.".into(),
        ));
    }
    let id = Uuid::new_v4().to_string();
    let dir = directory(&app, &id)?;
    fs::create_dir_all(&dir)?;
    fs::write(
        dir.join("plan.json"),
        serde_json::to_vec(&reviewed["query_plan"])?,
    )?;
    app.store
        .create_search(&id, &reviewed["query_plan"], &input.plan_sha256)?;
    let response = json!({"id":id,"status":"searching"});
    tokio::spawn(async move {
        let _permit = permit;
        match worker(&app, "literature-search", &dir, None)
            .await
            .and_then(|result| {
                ensure!(
                    result["run_id"] == id && result["plan_sha256"] == input.plan_sha256,
                    "Search provenance mismatch"
                );
                ensure!(
                    result["query_plan"] == reviewed["query_plan"],
                    "Search concepts changed"
                );
                verified_sources(&dir, &result)?;
                let bytes = fs::read(dir.join("search.json"))?;
                ensure!(
                    serde_json::from_slice::<Value>(&bytes)? == result,
                    "Search output mismatch"
                );
                let status = result["status"].as_str().context("Missing source status")?;
                ensure!(
                    ["ok", "partial", "unavailable"].contains(&status),
                    "Invalid source status"
                );
                app.store
                    .finish_search(&id, status, Some(&gates::hash(&bytes)), None)
            }) {
            Ok(()) => (),
            Err(error) => {
                tracing::error!(search=%id,error=%error,"literature job failed");
                let _ = app.store.finish_search(&id, "failed", None, Some("The literature tool stopped without a verified result. Start a new search."));
            }
        }
    });
    Ok((StatusCode::ACCEPTED, Json(response)))
}

pub async fn list(State(app): State<App>) -> ApiResult<Json<Value>> {
    Ok(Json(json!({"searches":app.store.list_searches()?})))
}

fn load(app: &App, id: &str) -> ApiResult<(store::Search, Option<Value>)> {
    let dir = directory(app, id)?;
    let job = app
        .store
        .get_search(id)?
        .ok_or(ApiError(StatusCode::NOT_FOUND, "Search not found".into()))?;
    let result = if let Some(sha) = &job.result_sha256 {
        gates::verify_file(&dir.join("search.json"), sha).map_err(|_| {
            ApiError(
                StatusCode::CONFLICT,
                "Saved literature evidence changed; cannot release this result.".into(),
            )
        })?;
        let result: Value = serde_json::from_slice(&fs::read(dir.join("search.json"))?)?;
        let verified = || -> Result<()> {
            ensure!(
                result["query_plan"] == job.plan && result["plan_sha256"] == job.plan_sha256,
                "Search plan mismatch"
            );
            ensure!(
                serde_json::from_slice::<Value>(&fs::read(dir.join("plan.json"))?)? == job.plan,
                "Saved search plan changed"
            );
            verified_sources(&dir, &result)?;
            Ok(())
        };
        verified().map_err(|_| {
            ApiError(
                StatusCode::CONFLICT,
                "Saved literature sources changed; cannot release this result.".into(),
            )
        })?;
        Some(result)
    } else {
        None
    };
    Ok((job, result))
}

pub async fn detail(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    let (job, result) = load(&app, &id)?;
    Ok(Json(json!({"job":job,"result":result})))
}

pub async fn download(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Response> {
    let (job, result) = load(&app, &id)?;
    let result = result.ok_or(ApiError(
        StatusCode::CONFLICT,
        "No completed literature result is available".into(),
    ))?;
    let sources = verified_sources(&directory(&app, &id)?, &result)?;
    Ok((
        [
            (header::CONTENT_TYPE, "application/json; charset=utf-8"),
            (
                header::CONTENT_DISPOSITION,
                "attachment; filename=genesis-literature.json",
            ),
        ],
        serde_json::to_vec_pretty(
            &json!({"job":job,"result":result,"normalized_sources":sources}),
        )?,
    )
        .into_response())
}

fn verified_sources(dir: &std::path::Path, result: &Value) -> Result<Value> {
    let expected = result["artifacts_sha256"]["normalized_sources.json"]
        .as_str()
        .context("Missing literature source inventory")?;
    let bytes = fs::read(dir.join("normalized_sources.json"))?;
    ensure!(
        gates::hash(&bytes) == expected,
        "Literature source hash mismatch"
    );
    Ok(serde_json::from_slice(&bytes)?)
}

pub async fn example(State(app): State<App>) -> ApiResult<Json<Value>> {
    let path = app.root.join("config/literature_example.json");
    if !path.exists() {
        return Err(ApiError(
            StatusCode::NOT_FOUND,
            "Saved example not yet available".into(),
        ));
    }
    Ok(Json(serde_json::from_slice(&fs::read(path)?)?))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalized_sources_cannot_change_after_search() {
        let dir = tempfile::tempdir().unwrap();
        let bytes = b"[]";
        fs::write(dir.path().join("normalized_sources.json"), bytes).unwrap();
        let result = json!({"artifacts_sha256":{"normalized_sources.json":gates::hash(bytes)}});
        assert_eq!(verified_sources(dir.path(), &result).unwrap(), json!([]));
        fs::write(dir.path().join("normalized_sources.json"), b"[{}]").unwrap();
        assert!(verified_sources(dir.path(), &result).is_err());
        assert!(verified_sources(dir.path(), &json!({})).is_err());
    }
}
