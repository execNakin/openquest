//! App-level evidence helper. No model action can dispatch a tool or alter science.
use crate::{ApiError, ApiResult, App, gates, investigation_model};
use anyhow::{Context, Result, ensure};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use rusqlite::params;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, process::Stdio, time::Duration};
use tokio::{io::AsyncWriteExt, process::Command};
use uuid::Uuid;

pub fn init(app: &App) -> Result<()> {
    app.store.connect()?.execute_batch(
        "CREATE TABLE IF NOT EXISTS helper_answers (
            id TEXT PRIMARY KEY,created_at TEXT NOT NULL,request TEXT NOT NULL,
            status TEXT NOT NULL,response TEXT,response_sha256 TEXT);
         CREATE TRIGGER IF NOT EXISTS helper_complete_immutable
         BEFORE UPDATE ON helper_answers WHEN OLD.status != 'pending'
         BEGIN SELECT RAISE(ABORT,'Helper evidence is immutable'); END;
         CREATE TRIGGER IF NOT EXISTS helper_no_delete BEFORE DELETE ON helper_answers
         BEGIN SELECT RAISE(ABORT,'Helper evidence is immutable'); END;
         CREATE TRIGGER IF NOT EXISTS helper_pending_transition
         BEFORE UPDATE ON helper_answers WHEN OLD.status = 'pending' AND
         (NEW.id != OLD.id OR NEW.created_at != OLD.created_at OR NEW.request != OLD.request
          OR NEW.status NOT IN ('completed','failed') OR NEW.response IS NULL
          OR NEW.response_sha256 IS NULL)
         BEGIN SELECT RAISE(ABORT,'Only a terminal helper observation may be saved'); END;",
    )?;
    let interrupted = serde_json::to_vec(&json!({
        "error":"Server interrupted; no automatic retry", "llm_used":null,
        "usage_unknown":true, "retry":false
    }))?;
    app.store.connect()?.execute(
        "UPDATE helper_answers SET status='failed',response=?1,response_sha256=?2 WHERE status='pending'",
        params![String::from_utf8(interrupted.clone())?, gates::hash(&interrupted)],
    )?;
    Ok(())
}

pub async fn config(State(app): State<App>) -> ApiResult<Json<Value>> {
    let mut knowledge = Vec::new();
    for (index, name) in ["source-integrity", "quantities"].iter().enumerate() {
        let path = format!("data/secondary/knowledge/{name}.md");
        let text = fs::read_to_string(app.root.join(&path))?;
        knowledge.push(json!({
            "id":format!("K{}", index + 1), "path":path, "sha256":gates::hash(text.as_bytes()),
            "text":text, "license":"CC0-1.0",
            "authorship":"Project-authored with coding-assistant help; team review pending"
        }));
    }
    let mut versions = json!({});
    for version in ["v1", "v2"] {
        let text = fs::read_to_string(
            app.root
                .join(format!("data/secondary/instructions-{version}.txt")),
        )?;
        versions[version] =
            json!({"text":text.trim(),"sha256":gates::hash(text.trim().as_bytes())});
    }
    Ok(Json(
        json!({"default_version":default_version(),"versions":versions,"knowledge":knowledge}),
    ))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Question {
    question: String,
    #[serde(default)]
    source_text: String,
    #[serde(default = "english")]
    language: String,
    #[serde(default = "default_version")]
    version: String,
}
fn english() -> String {
    "en".into()
}
fn default_version() -> String {
    "v2".into()
}
fn validate(input: &Question) -> Result<()> {
    investigation_model::text(&input.question, 3, 2000)?;
    investigation_model::text(&input.source_text, 0, 12000)?;
    ensure!(
        ["en", "th"].contains(&input.language.as_str()),
        "Choose English or Thai"
    );
    ensure!(
        ["v1", "v2"].contains(&input.version.as_str()),
        "Choose instruction version 1 or 2"
    );
    investigation_model::public_input(&input.question)?;
    investigation_model::public_input(&input.source_text)
}

async fn execute(app: &App, request: &Value) -> Result<Value> {
    let mut child = Command::new(app.root.join(".venv/bin/python"))
        .args(["-m", "genesis_science.cli", "helper-answer"])
        .current_dir(&*app.root)
        .env_remove("GENESIS_ACCESS_PASSWORD")
        .env_remove("GENESIS_DISCORD_WEBHOOK_URL")
        .kill_on_drop(true)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    child
        .stdin
        .take()
        .context("Helper input unavailable")?
        .write_all(&serde_json::to_vec(request)?)
        .await?;
    let output = tokio::time::timeout(Duration::from_secs(60), child.wait_with_output())
        .await
        .context("Helper deadline exceeded; no automatic retry")??;
    ensure!(
        output.stdout.len() < 200_000,
        "Helper response exceeded byte limit"
    );
    if !output.status.success() {
        let error: Value = serde_json::from_slice(&output.stderr)
            .unwrap_or(json!({"code":"worker_failed","message":"Helper stopped without a result"}));
        anyhow::bail!(
            "{}: {}",
            error["code"].as_str().unwrap_or("worker_failed"),
            error["message"].as_str().unwrap_or("Helper failed")
        );
    }
    let result: Value = serde_json::from_slice(&output.stdout)?;
    ensure!(
        result["ok"] == true && result["result"]["answer"].is_string(),
        "Invalid helper result"
    );
    Ok(result["result"].clone())
}

pub async fn answer(State(app): State<App>, Json(input): Json<Question>) -> ApiResult<Json<Value>> {
    validate(&input).map_err(|e| ApiError(StatusCode::UNPROCESSABLE_ENTITY, e.to_string()))?;
    let permit = app.chat_slots.clone().try_acquire_owned().map_err(|_| {
        ApiError(
            StatusCode::TOO_MANY_REQUESTS,
            "Two answers are in progress".into(),
        )
    })?;
    let id = Uuid::new_v4().to_string();
    let created = chrono::Utc::now().to_rfc3339();
    let request = json!({"question":input.question.trim(),"source_text":input.source_text,"language":input.language,"version":input.version});
    app.store
        .connect()?
        .execute(
            "INSERT INTO helper_answers(id,created_at,request,status) VALUES(?1,?2,?3,'pending')",
            params![id, created, serde_json::to_string(&request)?],
        )
        .map_err(anyhow::Error::from)?;
    let result = execute(&app, &request).await;
    drop(permit);
    let (status, response) = match result {
        Ok(value) => ("completed", value),
        Err(error) => (
            "failed",
            json!({"error":error.to_string(),"llm_used":null,"usage_unknown":true,"retry":false}),
        ),
    };
    let bytes = serde_json::to_vec(&response)?;
    let changed = app.store.connect()?.execute(
        "UPDATE helper_answers SET status=?1,response=?2,response_sha256=?3 WHERE id=?4 AND status='pending'",
        params![status, String::from_utf8(bytes.clone()).context("Invalid response")?, gates::hash(&bytes), id],
    ).map_err(anyhow::Error::from)?;
    if changed != 1 {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Helper observation was not saved".into(),
        ));
    }
    Ok(Json(
        json!({"id":id,"created_at":created,"request":request,"status":status,"response":response,"response_sha256":gates::hash(&bytes)}),
    ))
}

pub async fn detail(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    Uuid::parse_str(&id)
        .map_err(|_| ApiError(StatusCode::BAD_REQUEST, "Invalid helper ID".into()))?;
    use rusqlite::OptionalExtension;
    let row = app.store.connect()?.query_row(
        "SELECT created_at,request,status,response,response_sha256 FROM helper_answers WHERE id=?1", [&id],
        |r| Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,Option<String>>(3)?,r.get::<_,Option<String>>(4)?)),
    ).optional().map_err(anyhow::Error::from)?
        .ok_or(ApiError(StatusCode::NOT_FOUND,"Helper answer not found".into()))?;
    let response: Value = row
        .3
        .as_deref()
        .map(serde_json::from_str)
        .transpose()?
        .unwrap_or(Value::Null);
    if let Some(expected) = &row.4
        && gates::hash(&serde_json::to_vec(&response)?) != *expected
    {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Helper evidence changed".into(),
        ));
    }
    Ok(Json(
        json!({"id":id,"created_at":row.0,"request":serde_json::from_str::<Value>(&row.1)?,"status":row.2,"response":response,"response_sha256":row.4}),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use tokio::sync::Semaphore;
    #[test]
    fn sensitive_inputs_never_reach_the_helper() {
        let mut q = Question {
            question: "Are you a real person?".into(),
            source_text: String::new(),
            language: "en".into(),
            version: "v2".into(),
        };
        assert!(validate(&q).is_ok());
        q.source_text = "Patient record: an identifiable private case".into();
        assert!(validate(&q).is_err());
        q.source_text = String::new();
        q.question = "My personal genetic information".into();
        assert!(validate(&q).is_err());
        q.question = "Are you a real person?".into();
        q.version = "plain".into();
        assert!(validate(&q).is_err());
    }

    #[test]
    fn observations_and_interrupted_attempts_are_immutable() -> Result<()> {
        let root = std::env::temp_dir()
            .join("opencode")
            .join(format!("helper-{}", Uuid::new_v4()));
        fs::create_dir_all(&root)?;
        let app = App {
            root: Arc::new(root.clone()),
            store: crate::store::Store(root.join("test.sqlite3")),
            slots: Arc::new(Semaphore::new(2)),
            literature_slots: Arc::new(Semaphore::new(1)),
            chat_slots: Arc::new(Semaphore::new(2)),
            feedback: crate::feedback::Service::new(None)?,
        };
        init(&app)?;
        let connection = app.store.connect()?;
        connection.execute(
            "INSERT INTO helper_answers VALUES('test','now','{}','pending',NULL,NULL)",
            [],
        )?;
        assert!(
            connection
                .execute("UPDATE helper_answers SET request='changed'", [])
                .is_err()
        );
        init(&app)?;
        let (status, response, hash): (String, String, String) = connection.query_row(
            "SELECT status,response,response_sha256 FROM helper_answers WHERE id='test'",
            [],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        )?;
        assert_eq!(status, "failed");
        assert_eq!(gates::hash(response.as_bytes()), hash);
        assert!(
            connection
                .execute("UPDATE helper_answers SET status='pending'", [])
                .is_err()
        );
        assert!(
            connection
                .execute("DELETE FROM helper_answers", [])
                .is_err()
        );
        drop(connection);
        fs::remove_dir_all(root)?;
        Ok(())
    }
}
