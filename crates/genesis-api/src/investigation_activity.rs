//! Public execution events from committed revisions; no private reasoning or token drafts.
use crate::{ApiError, ApiResult, App, investigation, investigation_model::State as ResearchState};
use axum::{
    extract::{Path, Query, State},
    http::{HeaderMap, StatusCode},
    response::sse::{Event, KeepAlive, Sse},
};
use futures_util::{Stream, stream};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{convert::Infallible, time::Duration};

pub fn progress(state: &ResearchState) -> Value {
    let guidance = crate::investigation_tools::context(state)["workflow_guidance"].clone();
    json!({"next_role":guidance["research_role"],"next_action":guidance["next_artifact_action"],
        "remaining_artifacts":guidance["remaining_artifacts"],"pending":state.pending_operation,
        "report_sections":state.report.as_ref().map_or(0, |r|r.sections.len()),
        "notice":"Public decisions and actual tool observations. Roles use one configured model; workflow guidance is deterministic, not a separate model or private reasoning."})
}

pub fn public_event(row: &Value) -> Value {
    let action = row["action"].as_str().unwrap_or("");
    let observation = &row["observation"];
    let result = match action {
        "model_request" => {
            json!({"agent":row["arguments"]["agent"],"role":row["arguments"]["workflow_guidance"]["research_role"],"request_reserved":true})
        }
        "main_command" => json!({"message":row["arguments"]["message"]}),
        "agent_handoff" => row["arguments"].clone(),
        "model_response" => {
            json!({"tool":observation["decision"]["tool"],"summary":observation["decision"]["summary"],"provider":observation["provider"],"validation_error":observation["validation_error"]})
        }
        "search_observation" => {
            json!({"search":{"provider":observation["search"]["provider"],"query":observation["search"]["query"],"status":observation["search"]["status"],"error_code":observation["search"]["error_code"],"returned":observation["search"]["records"].as_array().map(Vec::len)}})
        }
        "open_observation" | "open_saved" => {
            json!({"source_id":row["arguments"]["source_id"],"access_level":observation["document"]["access_level"],"full_text_status":observation["document"]["full_text_status"],"error":observation["error"],"new_network_call":observation["new_network_call"]})
        }
        "search_reserved" => {
            json!({"query":row["arguments"]["branch"]["query"],"provider":row["arguments"]["branch"]["provider"],"attempt_consumed":true})
        }
        "read_source" => {
            json!({"source_id":observation["source_id"],"locator":observation["locator"],"offset":observation["offset"],"characters":observation["text"].as_str().map(|s|s.chars().count())})
        }
        "read_report_section" => {
            json!({"index":observation["index"],"characters":observation["section"]["text"].as_str().map(|s|s.chars().count())})
        }
        "resource_checkpoint" | "action_checkpoint" => Value::Null,
        _ => observation.clone(),
    };
    json!({"revision":row["revision"],"at":row["at"],"actor":row["actor"],"action":action,
        "observation":result,"hash":row["hash"],"previous_hash":row["previous_hash"]})
}

#[derive(Deserialize)]
pub struct Cursor {
    after: Option<u64>,
}

pub async fn poll(
    State(app): State<App>,
    Path(id): Path<String>,
    Query(cursor): Query<Cursor>,
) -> ApiResult<axum::Json<Value>> {
    let record = investigation::load(&app, &id)?;
    if cursor.after.is_some_and(|n| n > record.revision) {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Activity cursor is ahead of the saved revision".into(),
        ));
    }
    let rows = app
        .store
        .investigation_activity(&id, cursor.after, record.revision)?;
    Ok(axum::Json(json!({
        "activity": rows, "revision": record.revision, "chain_verified": true
    })))
}

pub async fn events(
    State(app): State<App>,
    Path(id): Path<String>,
    Query(cursor): Query<Cursor>,
    headers: HeaderMap,
) -> ApiResult<Sse<impl Stream<Item = Result<Event, Infallible>>>> {
    let record = investigation::load(&app, &id)?;
    let after = headers
        .get("last-event-id")
        .and_then(|v| v.to_str().ok())
        .map(|v| v.parse::<u64>())
        .transpose()
        .map_err(|_| ApiError(StatusCode::BAD_REQUEST, "Invalid activity cursor".into()))?
        .or(cursor.after);
    if after.is_some_and(|n| n > record.revision) {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Activity cursor is ahead of the saved revision".into(),
        ));
    }
    let events = stream::unfold(
        (app, id, after, false),
        |(app, id, mut after, ended)| async move {
            if ended {
                return None;
            }
            loop {
                let packet = (|| -> anyhow::Result<Option<(Event, bool)>> {
                    let record = app
                        .store
                        .investigation(&id)?
                        .ok_or_else(|| anyhow::anyhow!("Investigation missing"))?;
                    if after == Some(record.revision) {
                        return Ok(None);
                    }
                    let rows = app
                        .store
                        .investigation_activity(&id, after, record.revision)?;
                    after = Some(record.revision);
                    let packet = json!({"detail":investigation::response(record),"activity":rows,"chain_verified":true});
                    Ok(Some((
                        Event::default()
                            .event("progress")
                            .id(after.unwrap().to_string())
                            .json_data(packet)?,
                        false,
                    )))
                })();
                match packet {
                    Ok(Some((event, ended))) => return Some((Ok(event), (app, id, after, ended))),
                    Err(_) => {
                        return Some((
                            Ok(Event::default().event("activity_error").data(
                                "Could not verify saved execution events; reconnect to retry.",
                            )),
                            (app, id, after, true),
                        ));
                    }
                    Ok(None) => tokio::time::sleep(Duration::from_millis(500)).await,
                }
            }
        },
    );
    Ok(Sse::new(events).keep_alive(KeepAlive::new().interval(Duration::from_secs(10))))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn public_events_show_actual_observations_without_full_model_text() {
        let response = public_event(
            &json!({"action":"model_response","observation":{"assistant_text":"private fixture payload","decision":{"tool":"search_branch","summary":"Public fixture summary"},"provider":{"research_role":"ARCHIVIST"}}}),
        );
        assert_eq!(response["observation"]["summary"], "Public fixture summary");
        assert!(response["observation"].get("assistant_text").is_none());
        let search = public_event(
            &json!({"action":"search_observation","observation":{"search":{"provider":"crossref","query":"synthetic test","status":"unavailable","records":[],"error_code":"fixture_timeout"}}}),
        );
        assert_eq!(search["observation"]["search"]["returned"], 0);
        assert_eq!(
            search["observation"]["search"]["error_code"],
            "fixture_timeout"
        );
        assert!(search["observation"]["search"].get("records").is_none());
    }
}
