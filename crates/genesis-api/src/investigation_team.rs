//! One coordinator owns the plan. Concurrent readers can only propose exact evidence.
use super::*;
use futures_util::future::join_all;
use std::collections::HashSet;

pub(super) async fn cancelled(app: &App, id: &str) -> Result<()> {
    loop {
        tokio::time::sleep(Duration::from_millis(500)).await;
        let row = app
            .store
            .investigation(id)?
            .context("Missing investigation")?;
        if row.state.stop_requested || row.state.status != "running" {
            return Ok(());
        }
    }
}

fn matches_branch(r: &Value, b: &model::Branch) -> bool {
    r["provider"] == b.provider
        && r["query"]
            .as_str()
            .is_some_and(|q| q.trim().eq_ignore_ascii_case(b.query.trim()))
}
pub(super) fn reserve_search(s: &mut model::State, b: &model::Branch) -> Result<()> {
    if let Some(t) = &mut s.team {
        ensure!(
            !s.searches.iter().any(|q| matches_branch(q, b))
                && !t
                    .jobs
                    .iter()
                    .any(|j| j["status"] == "running" && matches_branch(&j["branch"], b)),
            "Duplicate search"
        );
        let id = format!("S{}", s.usage.searches + 1);
        t.jobs.push(json!({"kind":"search","id":id,"parent":if t.handled<t.commands.len(){"Main"}else{"Planner"},"branch":b,"status":"running","at":chrono::Utc::now().to_rfc3339()}));
    }
    Ok(())
}
pub(super) fn complete_search(s: &mut model::State, b: &model::Branch, r: &Value) {
    if let Some(t) = &mut s.team {
        if let Some(j) = t
            .jobs
            .iter_mut()
            .find(|j| j["status"] == "running" && matches_branch(&j["branch"], b))
        {
            j["status"] = if s.stop_requested {
                json!("cancelled")
            } else {
                r["status"].clone()
            };
            j["count"] = json!(r["records"].as_array().map(Vec::len));
            j["error"] = r["error_code"].clone();
        }
        s.pending_operation = t.jobs.iter().find(|j| j["status"] == "running").cloned();
    }
}
pub(super) fn coordinator(s: &model::State) -> Value {
    let mut c = tools::context(s);
    if let Some(t) = &s.team {
        let main = t.handled < t.commands.len();
        c["agent"] = json!(if main { "Main" } else { "Planner" });
        c["directions"] = json!(
            t.commands
                .iter()
                .take(t.handled + 1)
                .rev()
                .take(4)
                .collect::<Vec<_>>()
        );
        c["recent_jobs"] = json!(t.jobs.iter().rev().take(6).collect::<Vec<_>>());
        c["already_read"] = json!(t.reads);
        if main || model::coverage(s)["criteria_met"] != true {
            c["tools"] = tools::catalog(s);
        } else {
            for tool in tools::catalog(s).as_array().unwrap() {
                if matches!(tool["name"].as_str(), Some("revise_plan" | "search_branch"))
                    && !c["tools"].as_array().unwrap().contains(tool)
                {
                    c["tools"].as_array_mut().unwrap().push(tool.clone());
                }
            }
        }
        if !assignments(s, 3).is_empty() {
            c["tools"].as_array_mut().unwrap().push(json!({"name":"spawn_readers","purpose":"Delegate a focused follow-up to up to three independent readers of unused abstracts. Each can return one verified quote.","arguments_schema":{"type":"object","required":["focus"],"additionalProperties":false,"properties":{"focus":{"type":"string","minLength":5,"maxLength":500}}}}));
        }
        if s.report.is_some() {
            c["conclusion_review"] = json!(
                "Assess conflicting results and gaps against the directions. Inspect truncated sections with read_report_section. Delegate further work if it could change the conclusion. Explain remaining uncertainty before finish."
            );
        }
    }
    c
}
pub(super) fn superseded(before: &model::State, after: &model::State) -> bool {
    before.team.as_ref().is_some_and(|t| {
        t.handled == t.commands.len()
            && after
                .team
                .as_ref()
                .is_some_and(|a| a.commands.len() > t.handled)
    })
}
pub(super) fn check_decision(s: &model::State, tool: &str, args: &Value) -> Result<()> {
    if let Some(t) = &s.team {
        if tool == "open_source" {
            ensure!(
                !s.documents
                    .iter()
                    .any(|d| d["record_id"] == args["source_id"]),
                "Already opened. Use saved evidence or seek a different source"
            );
        }
        if tool == "read_source" {
            ensure!(
                !t.reads.contains(args),
                "Already read. Save evidence or change source or offset"
            );
        }
        if tool == "finish" {
            ensure!(
                t.handled == t.commands.len(),
                "Planner must review the conclusion after Main hands back control"
            );
        }
    }
    Ok(())
}
pub(super) fn acknowledge(
    app: &App,
    id: &str,
    before: &model::State,
    tool: &str,
    args: &Value,
    summary: &Value,
) -> Result<()> {
    let Some(t) = &before.team else { return Ok(()) };
    let main = t.handled < t.commands.len();
    if main || tool == "read_source" {
        app.store.edit_investigation(
            id,
            None,
            "system",
            "agent_handoff",
            json!({"tool":tool,"summary":summary}),
            |s| {
                let team = s.team.as_mut().context("Missing team")?;
                if main {
                    team.handled += 1;
                }
                if tool == "read_source" {
                    team.reads.push(args.clone());
                }
                Ok(s.last_observation.clone())
            },
        )?;
    }
    Ok(())
}

// Each reader gets a disjoint set of eligible saved abstracts. It cannot run other tools.
fn assignments(s: &model::State, wanted: usize) -> Vec<Vec<Value>> {
    let Some(t) = &s.team else { return vec![] };
    let mut seen = HashSet::new();
    let n = wanted
        .min(s.plan.budget.actions.saturating_sub(s.usage.actions) as usize)
        .min(
            s.plan
                .budget
                .model_calls
                .saturating_sub(s.usage.model_calls + 1) as usize,
        );
    if n == 0 {
        return vec![];
    }
    let mut groups = vec![vec![]; n];
    let mut index = 0;
    for r in &s.sources {
        let Some(text) = r["abstract"].as_str() else {
            continue;
        };
        let Some(id) = r["record_id"].as_str() else {
            continue;
        };
        if text.trim().is_empty()
            || model::excluded(s, id)
            || model::retracted(s, id)
            || s.evidence.iter().any(|e| e.source_id == id)
            || t.jobs.iter().any(|j| {
                !matches!(
                    j["status"].as_str(),
                    Some("superseded" | "interrupted" | "cancelled")
                ) && j["sources"]
                    .as_array()
                    .is_some_and(|ids| ids.iter().any(|v| v == id))
            })
            || !seen.insert(r["canonical_id"].as_str().unwrap_or(id))
        {
            continue;
        }
        groups[index%n].push(json!({"record_id":id,"title":r["title"],"abstract":text.chars().take(4500).collect::<String>(),"evidence_type":r["evidence_type"]}));
        index += 1;
        if index == n * 4 {
            break;
        }
    }
    groups.retain(|g| !g.is_empty());
    groups
}
async fn reader(
    app: &App,
    id: &str,
    s: &model::State,
    group: Vec<Value>,
    slot: usize,
    focus: &str,
) -> Result<()> {
    let job = format!("R{}", s.usage.model_calls + slot as u64 + 1);
    let sources = group
        .iter()
        .map(|r| r["record_id"].clone())
        .collect::<Vec<_>>();
    let mut catalog = tools::catalog(s);
    catalog
        .as_array_mut()
        .unwrap()
        .retain(|x| matches!(x["name"].as_str(), Some("record_evidence" | "stop")));
    let parent = if s
        .team
        .as_ref()
        .is_some_and(|t| t.handled < t.commands.len())
    {
        "Main"
    } else {
        "Planner"
    };
    let context = json!({"agent":"Reader","job":job,"focus":focus,"brief":s.brief,"sources":group,"tools":catalog,"directions":s.team.as_ref().and_then(|t|t.commands.get(t.handled).or_else(||t.commands.last())),"workflow_guidance":{"research_role":"ARCHIVIST"}});
    app.store.edit_investigation(id,None,"system","model_request",context.clone(),|s|{
        active_action(s)?;
        ensure!(s.usage.model_calls<s.plan.budget.model_calls,"Model budget exhausted");
        s.usage.model_calls+=1;
        s.team.as_mut().context("Missing team")?.jobs.push(json!({"kind":"reader","id":job,"parent":parent,"focus":focus,"sources":sources,"status":"running","at":chrono::Utc::now().to_rfc3339()}));
        s.pending_operation=Some(json!({"kind":"readers","role":"ARCHIVIST"}));
        Ok(json!({"job":job,"attempt_consumed":true}))
    })?;
    let start = Instant::now();
    let response = worker(app, id, "investigation-turn", &context).await;
    let action = if response.is_ok() {
        "model_response"
    } else {
        "model_failure"
    };
    app.store
        .edit_investigation(id, None, "model", action, json!({"job":job}), |state| {
            state.usage.elapsed_seconds = state
                .usage
                .elapsed_seconds
                .max(s.usage.elapsed_seconds + start.elapsed().as_secs());
            state.llm_used |= response.is_ok();
            let mut result = response.unwrap_or_else(|e| json!({"error":e.to_string()}));
            if let Some(tokens) = result["provider"]["tokens"].as_u64() {
                state.usage.tokens += tokens;
            } else {
                state.usage.unknown_usage += 1;
            }
            let mut args = result["decision"]["arguments"].clone();
            let outcome = (|| -> Result<Value> {
                active_action(state)?;
                ensure!(!superseded(s, state), "New direction received");
                state.usage.actions += 1;
                if let Some(error) = result["validation_error"].as_str() {
                    anyhow::bail!("{error}");
                }
                ensure!(
                    result["decision"]["tool"] == "record_evidence",
                    "No evidence submitted"
                );
                ensure!(
                    sources.contains(&args["source_id"]) && args["locator"] == "abstract",
                    "Outside reader assignment"
                );
                ensure!(
                    !state.evidence.iter().any(|e| e.id == job),
                    "Evidence ID already used"
                );
                args["id"] = json!(job);
                model::apply(state, "record_evidence", args, "model")
            })();
            let stale = superseded(s, state);
            let t = state.team.as_mut().context("Missing team")?;
            let j = t
                .jobs
                .iter_mut()
                .find(|j| j["id"] == job)
                .context("Missing reader")?;
            j["status"] = json!(if state.stop_requested {
                "cancelled"
            } else if stale {
                "superseded"
            } else if outcome.is_ok() {
                "accepted"
            } else {
                "skipped"
            });
            j["error"] = json!(outcome.err().map(|e| e.to_string()));
            result["reader"] = j.clone();
            if !t.jobs.iter().any(|j| j["status"] == "running") {
                state.pending_operation = None;
            }
            Ok(result)
        })?;
    Ok(())
}
pub(super) async fn dispatch(app: &App, id: &str, row: &Record) -> Result<bool> {
    let s = &row.state;
    let Some(t) = &s.team else { return Ok(false) };
    if t.handled < t.commands.len() {
        return Ok(false);
    }
    if model::coverage(s)["criteria_met"] != true {
        let mut providers = HashSet::new();
        let limit = 3
            .min(s.plan.budget.searches.saturating_sub(s.usage.searches))
            .min(s.plan.budget.actions.saturating_sub(s.usage.actions));
        let branches = s
            .plan
            .branches
            .iter()
            .filter(|b| {
                !s.searches.iter().any(|q| matches_branch(q, b)) && providers.insert(&b.provider)
            })
            .take(limit as usize)
            .collect::<Vec<_>>();
        if branches.is_empty() {
            return Ok(false);
        }
        let results = join_all(branches.iter().map(|b| {
            execute_action(
                app,
                id,
                "system",
                "search_branch",
                json!({"branch_id":b.id}),
            )
        }))
        .await;
        if results.iter().all(Result::is_err) {
            results.into_iter().collect::<Result<Vec<_>>>()?;
        }
        return Ok(true);
    }
    let required: usize = if s.brief.research_mode == "medical" {
        3
    } else {
        2
    };
    let groups = assignments(s, required.saturating_sub(s.evidence.len()));
    run_readers(
        app,
        id,
        s,
        groups,
        "Find relevant evidence including contradictory findings and limitations",
    )
    .await
}
pub(super) async fn delegate(app: &App, id: &str, s: &model::State, args: Value) -> Result<()> {
    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Assignment {
        focus: String,
    }
    let assignment: Assignment = serde_json::from_value(args)?;
    model::text(&assignment.focus, 5, 500)?;
    let groups = assignments(s, 3);
    ensure!(!groups.is_empty(), "No unused abstracts or reader budget");
    run_readers(app, id, s, groups, &assignment.focus).await?;
    Ok(())
}
async fn run_readers(
    app: &App,
    id: &str,
    s: &model::State,
    groups: Vec<Vec<Value>>,
    focus: &str,
) -> Result<bool> {
    if groups.is_empty() {
        return Ok(false);
    }
    for result in join_all(
        groups
            .into_iter()
            .enumerate()
            .map(|(i, g)| reader(app, id, s, g, i, focus)),
    )
    .await
    {
        result?;
    }
    Ok(true)
}
