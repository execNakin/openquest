use crate::{App, gates, store::Run};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{fs, path::Path, time::Duration};
use tokio::process::Command;

pub(crate) fn read(path: &Path) -> Result<Value> {
    Ok(serde_json::from_slice(&fs::read(path)?)?)
}
pub(crate) fn save(path: &Path, value: &Value) -> Result<String> {
    let bytes = serde_json::to_vec_pretty(value)?;
    let sha = gates::hash(&bytes);
    let temporary = path.with_extension("json.pending");
    fs::write(&temporary, bytes)?;
    fs::rename(temporary, path)?;
    Ok(sha)
}

pub(crate) fn snapshot_code(app: &App, directory: &Path) -> Result<()> {
    let mut sources = serde_json::Map::new();
    for sub in ["python/genesis_science", "crates/genesis-api/src"] {
        for entry in fs::read_dir(app.root.join(sub))? {
            let path = entry?.path();
            if path.is_file()
                && matches!(path.extension().and_then(|v| v.to_str()), Some("py" | "rs"))
            {
                let name = path.strip_prefix(&*app.root)?.to_string_lossy().to_string();
                let bytes = fs::read(&path)?;
                sources.insert(
                    name,
                    json!({"sha256":gates::hash(&bytes),"content":String::from_utf8(bytes)?}),
                );
            }
        }
    }
    for name in [
        "Cargo.toml",
        "crates/genesis-api/Cargo.toml",
        "Cargo.lock",
        "pyproject.toml",
        "uv.lock",
    ] {
        let bytes = fs::read(app.root.join(name))?;
        sources.insert(
            name.into(),
            json!({"sha256":gates::hash(&bytes),"content":String::from_utf8(bytes)?}),
        );
    }
    save(
        &directory.join("code_snapshot.json"),
        &Value::Object(sources),
    )?;
    Ok(())
}

pub fn seal(directory: &Path) -> Result<String> {
    let mut inventory = serde_json::Map::new();
    for entry in fs::read_dir(directory)? {
        let path = entry?.path();
        if path.is_file()
            && path
                .file_name()
                .is_some_and(|v| v != "sealed_artifacts.json")
        {
            inventory.insert(
                path.file_name().unwrap().to_string_lossy().into(),
                json!(gates::hash(&fs::read(&path)?)),
            );
        }
    }
    save(
        &directory.join("sealed_artifacts.json"),
        &Value::Object(inventory),
    )
}

pub fn verify_seal(directory: &Path, expected: &str) -> Result<()> {
    gates::verify_file(&directory.join("sealed_artifacts.json"), expected)?;
    let inventory = read(&directory.join("sealed_artifacts.json"))?;
    for (name, sha) in inventory.as_object().context("Invalid artifact seal")? {
        ensure!(
            Path::new(name).file_name().and_then(|v| v.to_str()) == Some(name.as_str()),
            "Unsafe artifact path"
        );
        gates::verify_file(
            &directory.join(name),
            sha.as_str().context("Invalid artifact hash")?,
        )?;
    }
    Ok(())
}

pub(crate) async fn tool(
    app: &App,
    id: &str,
    command: &str,
    extra: &[(&str, String)],
) -> Result<()> {
    let dir = app.root.join("runtime/runs").join(id);
    tool_at(app, id, command, extra, &dir).await
}

pub(crate) async fn tool_at(
    app: &App,
    id: &str,
    command: &str,
    extra: &[(&str, String)],
    dir: &Path,
) -> Result<()> {
    let source_dir = if command == "agent-chat-turn" {
        dir.to_path_buf()
    } else {
        app.root.join("runtime/runs").join(id)
    };
    let code = read(&source_dir.join("code_snapshot.json"))?;
    for (name, source) in code.as_object().context("Missing code snapshot")? {
        gates::verify_file(
            &app.root.join(name),
            source["sha256"].as_str().context("Missing source hash")?,
        )?;
    }
    let mut process = Command::new(app.root.join(".venv/bin/python"));
    process
        .arg("-m")
        .arg("genesis_science.cli")
        .arg(command)
        .arg("--directory")
        .arg(dir)
        .arg("--gene-sets")
        .arg(dir.join("gene_sets.json"))
        .current_dir(&*app.root)
        .env_remove("GENESIS_ACCESS_PASSWORD")
        .env_remove("GENESIS_DISCORD_WEBHOOK_URL")
        .env("OPENBLAS_NUM_THREADS", "1")
        .env("OMP_NUM_THREADS", "1")
        .kill_on_drop(true);
    if !["advise", "review", "agent-turn", "agent-chat-turn"].contains(&command) {
        process.env_remove("GENESIS_LLM_API_KEY");
        process.env_remove("NVIDIA_API_KEY");
    }
    for (key, value) in extra {
        process.arg(key).arg(value);
    }
    let start = std::time::Instant::now();
    let output = match tokio::time::timeout(Duration::from_secs(90), process.output()).await {
        Ok(output) => output?,
        Err(_) => {
            save(
                &dir.join(format!("tool_{command}.json")),
                &json!({"command":command,"success":false,
                "timeout":true,"duration_ms":start.elapsed().as_millis(),"message":"Worker terminated at 90-second deadline"}),
            )?;
            bail!("Scientific tool timeout; no result produced");
        }
    };
    let stdout = String::from_utf8_lossy(&output.stdout);
    let stderr = String::from_utf8_lossy(&output.stderr);
    let log = json!({"command":command,"duration_ms":start.elapsed().as_millis(),
        "success":output.status.success(),"stdout":stdout,"stderr":stderr});
    save(&dir.join(format!("tool_{command}.json")), &log)?;
    if !output.status.success() {
        if let Ok(error) = serde_json::from_str::<Value>(&stderr) {
            bail!(
                "{}: {}",
                error["code"].as_str().unwrap_or("tool_failure"),
                error["message"]
                    .as_str()
                    .unwrap_or("Unknown scientific error")
            );
        }
        bail!("{command} worker failed; inspect tool_{command}.json");
    }
    Ok(())
}

pub async fn pipeline(app: &App, id: &str) -> Result<()> {
    let started = std::time::Instant::now();
    let run = app.store.get(id)?.context("Unknown run")?;
    let dir = app.root.join("runtime/runs").join(id);
    let sha = run.plan_sha256.clone();
    let plan = run.plan;
    let args = [("--plan-sha", sha.clone())];
    gates::verify_file(&dir.join("plan.json"), &sha)?;
    fs::copy(
        app.root.join("config/gene_sets.json"),
        dir.join("gene_sets.json"),
    )?;
    fs::copy(
        app.root.join("config/references.json"),
        dir.join("references.json"),
    )?;
    snapshot_code(app, &dir)?;
    if plan["execution"] == "planner_workers_v1" {
        return crate::agent::run(app, id, started).await;
    }
    tool(app, id, "advise", &args).await?;
    app.store.event(
        id,
        "retrieve",
        "ARCHIVIST",
        "Prepared versioned synthetic cohorts and reference registry",
        json!({"source":"synthetic","references":"references.json"}),
    )?;
    tool(
        app,
        id,
        "prepare",
        &[
            ("--seed", plan["seed"].to_string()),
            ("--scenario", plan["scenario"].as_str().unwrap().into()),
        ],
    )
    .await?;
    let manifest = read(&dir.join("manifest.json"))?;
    app.store.event(id,"audit_data","BIOLOGIST","Auditing phenotype, participant overlap, matrix values, and design rank",json!({"discovery_samples":manifest["discovery"]["sample_count"],"holdout_samples":manifest["holdout"]["sample_count"]}))?;
    app.store.event(
        id,
        "plan",
        "VALIDATOR",
        "Analysis plan frozen before discovery",
        json!({"sha256":sha,"method":plan["method"]}),
    )?;
    gates::verify_file(&dir.join("plan.json"), &sha)?;
    app.store.event(
        id,
        "discover",
        "EXPERIMENTER",
        "Running covariate-adjusted OLS, BH, 200 bootstrap resamples, and exploratory enrichment",
        json!({"holdout_access":false}),
    )?;
    tool(app, id, "discover", &args).await?;
    let discovery = read(&dir.join("discovery.json"))?;
    let discovery_sha = gates::hash(&fs::read(dir.join("discovery.json"))?);
    let registry = gates::select_candidates(&discovery, &plan, &sha, &discovery_sha)?;
    app.store.event(id,"challenge","NEMESIS","Challenging discovery quality and recording limitations",json!({"discovery_eligible":discovery["rows"].as_array().unwrap().iter().filter(|r|r["eligible"]==true).count()}))?;
    tool(app, id, "review", &args).await?;
    let review = read(&dir.join("review.json"))?;
    ensure!(
        review["checks"]
            .as_array()
            .context("Missing critic checks")?
            .iter()
            .all(|c| c["passed"] == true),
        "Critic checks did not pass"
    );
    gates::verify_file(&dir.join("plan.json"), &sha)?;
    gates::verify_file(&dir.join("discovery.json"), &discovery_sha)?;
    let registry_sha = save(&dir.join("registry.json"), &registry)?;
    app.store.registry(id, &registry_sha)?;
    let count = registry["candidates"].as_array().unwrap().len();
    app.store.event(
        id,
        "lock",
        "VALIDATOR",
        "Candidate family and directions locked; independent Rust discovery verification passed",
        json!({"registry_sha256":registry_sha,"candidates":count}),
    )?;
    let mut summary = if count == 0 {
        save(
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
        json!({"outcome":"null","locked":0,"replicated":0,"not_replicated":0,"inconclusive":0,"verified":true})
    } else {
        gates::verify_file(&dir.join("registry.json"), &registry_sha)?;
        gates::verify_file(&dir.join("plan.json"), &sha)?;
        app.store.consume_holdout(id)?;
        app.store.event(
            id,
            "replicate",
            "VALIDATOR",
            "One-use holdout permit consumed; evaluating the entire locked gene family",
            json!({"registry_sha256":registry_sha,"holdout_used":true}),
        )?;
        tool(
            app,
            id,
            "replicate",
            &[
                ("--plan-sha", sha.clone()),
                ("--registry-sha", registry_sha.clone()),
            ],
        )
        .await?;
        gates::verify_file(&dir.join("plan.json"), &sha)?;
        gates::verify_file(&dir.join("registry.json"), &registry_sha)?;
        gates::verify_replication(
            &read(&dir.join("replication.json"))?,
            &registry,
            &plan,
            &sha,
            &registry_sha,
        )?
    };
    summary["duration_ms"] = json!(started.elapsed().as_millis());
    summary["synthetic"] = json!(true);
    summary["llm_used"] = json!(plan["mode"] == "live");
    let planning = read(&dir.join("planning.json"))?;
    let model_tokens = planning["tokens"]
        .as_u64()
        .zip(review["advice"]["tokens"].as_u64())
        .map(|(a, b)| a + b);
    summary["tokens"] = json!(model_tokens);
    summary["model"] = planning["model"].clone();
    summary["provider_cost"] = Value::Null;
    summary["tool_calls"] = json!(if count == 0 { 4 } else { 5 });
    save(&dir.join("verification.json"), &summary)?;
    summary["sealed_manifest_sha256"] = json!(seal(&dir)?);
    app.store.event(
        id,
        "report",
        "VALIDATOR",
        "Released computed evidence with verified claims; all outcomes retained",
        summary.clone(),
    )?;
    app.store.finish(id, "completed", Some(&summary), None)?;
    Ok(())
}

pub fn report(run: &Run) -> String {
    format!(
        "# GENESIS MED — research report\n\nRun: `{}`\n\nQuestion: {}\n\nStatus: **{}**\n\nData: **entirely synthetic**. Gene names are illustrative; these are not findings about real asthma.\n\n## Frozen protocol\n\n```json\n{}\n```\n\nPlan SHA-256: `{}`\n\nRegistry SHA-256: `{}`\n\nHoldout consumed: {}\n\n## Independently verified outcome\n\n```json\n{}\n```\n\n{}\n\n## Limits\n\nResearch education only. No diagnosis or treatment advice. Association does not establish causation. The engine is SciPy OLS, not limma empirical Bayes. Exploratory gene-label enrichment uses synthetic teaching sets, not validated biological pathways. Offline mode uses rule-based roles, with no LLM inference. Logical holdout separation is not an OS sandbox. Real GEO analysis and controlled LLM comparisons remain unperformed.\n\n## Reproduce\n\nDownload and extract the evidence ZIP. From the project root run `uv run genesis-science replay --directory /path/to/extracted-bundle`. Replay is an audit, not a new independent experiment. See `docs/methodology.md`.\n",
        run.id,
        run.plan["question"].as_str().unwrap_or(""),
        run.status,
        serde_json::to_string_pretty(&run.plan).unwrap_or_default(),
        run.plan_sha256,
        run.registry_sha256.as_deref().unwrap_or("Not locked"),
        run.holdout_used,
        run.result
            .as_ref()
            .map(|v| serde_json::to_string_pretty(v).unwrap_or_default())
            .unwrap_or_else(|| "null".into()),
        run.error
            .as_ref()
            .map(|e| format!("Gate/tool failure: {e}"))
            .unwrap_or_default()
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sealed_artifacts_reject_post_run_tampering() {
        let directory = tempfile::tempdir().unwrap();
        save(
            &directory.path().join("discovery.json"),
            &json!({"effect":1}),
        )
        .unwrap();
        let sha = seal(directory.path()).unwrap();
        verify_seal(directory.path(), &sha).unwrap();
        save(
            &directory.path().join("discovery.json"),
            &json!({"effect":10}),
        )
        .unwrap();
        assert!(verify_seal(directory.path(), &sha).is_err());
        let revised = seal(directory.path()).unwrap();
        assert_ne!(sha, revised);
        assert!(verify_seal(directory.path(), &sha).is_err());
    }
}
