//! Additive SQLite ledger; no rewriting or resetting legacy tables or source snapshots.
use crate::{gates::hash, investigation_model::State, store::Store};
use anyhow::{Context, Result, ensure};
use chrono::Utc;
use rusqlite::{OptionalExtension, TransactionBehavior, params};
use serde::Serialize;
use serde_json::{Value, json};

#[derive(Serialize)]
pub struct Record {
    pub id: String,
    pub revision: u64,
    pub state: State,
    pub hash: String,
    pub updated_at: String,
}

fn now() -> String {
    Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Millis, true)
}
impl Store {
    pub fn init_investigations(&self) -> Result<()> {
        self.connect()?.execute_batch("CREATE TABLE IF NOT EXISTS investigations(id TEXT PRIMARY KEY,revision INTEGER NOT NULL,hash TEXT NOT NULL,updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS investigation_revisions(id TEXT NOT NULL,revision INTEGER NOT NULL,payload TEXT NOT NULL,hash TEXT NOT NULL,PRIMARY KEY(id,revision));
        CREATE TRIGGER IF NOT EXISTS immutable_investigation_update BEFORE UPDATE ON investigation_revisions BEGIN SELECT RAISE(ABORT,'Research revisions are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_investigation_delete BEFORE DELETE ON investigation_revisions BEGIN SELECT RAISE(ABORT,'Research revisions are append-only'); END;")?;
        for row in self.investigations()? {
            if row.state.status == "running" {
                self.edit_investigation(&row.id, Some(row.revision), "system", "interrupted", json!({}), |s| {
                    if let Some(mut team)=s.team.take(){
                        for j in team.jobs.iter_mut().filter(|j|j["status"]=="running") {
                            j["status"]=json!("interrupted");
                            if j["kind"]=="reader" {s.usage.unknown_usage+=1;}
                            if j["kind"]=="search" {
                                let branch=serde_json::from_value(j["branch"].clone())?;
                                crate::investigation_model::merge_search(s,json!({"provider":j["branch"]["provider"],"query":j["branch"]["query"],"status":"unavailable","error_code":"server_interrupted_after_reservation","records":[],"normalized_sources":[],"untrusted_content":true,"searched_at":j["at"],"request_log":[],"call_counts":{}}),&branch)?;
                            }
                        }
                        s.team=Some(team);
                    }
                    if let Some(pending) = s.pending_operation.take() {
                        if pending["kind"] == "model" { s.usage.unknown_usage += 1; }
                        if pending["kind"] == "search" && s.team.is_none() {
                            let branch = serde_json::from_value(pending["branch"].clone())?;
                            crate::investigation_model::merge_search(s, json!({"provider":pending["branch"]["provider"],"query":pending["branch"]["query"],"status":"unavailable","error_code":"server_interrupted_after_reservation; result unknown","records":[],"normalized_sources":[],"untrusted_content":true,"searched_at":pending["at"],"request_log":[],"call_counts":{}}), &branch)?;
                        }
                    }
                    s.status = "interrupted".into();
                    s.stop_reason = Some("Server interrupted; reserved attempts remain consumed. Explicit bounded recovery is available.".into());
                    Ok(json!({"automatic_retry":false}))
                })?;
            }
        }
        Ok(())
    }
    pub fn create_investigation(&self, id: &str, state: &State) -> Result<Record> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let at = now();
        let payload = serde_json::to_string(
            &json!({"id":id,"revision":0,"at":at,"actor":"user","action":"create","arguments":state.brief,"observation":state.last_observation,"previous_hash":"GENESIS-RESEARCH","state":state}),
        )?;
        let digest = hash(payload.as_bytes());
        tx.execute(
            "INSERT INTO investigation_revisions VALUES(?1,0,?2,?3)",
            params![id, payload, digest],
        )?;
        tx.execute(
            "INSERT INTO investigations VALUES(?1,0,?2,?3)",
            params![id, digest, at],
        )?;
        tx.commit()?;
        self.investigation(id)?.context("New investigation missing")
    }
    pub fn investigation(&self, id: &str) -> Result<Option<Record>> {
        let c = self.connect()?;
        let head: Option<(u64,String,String,String,String)> = c.query_row("SELECT i.revision,i.hash,i.updated_at,r.payload,r.hash FROM investigations i LEFT JOIN investigation_revisions r ON r.id=i.id AND r.revision=i.revision WHERE i.id=?1",[id],|r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?))).optional()?;
        head.map(|(revision, digest, at, payload, row_hash)| {
            ensure!(
                digest == row_hash && hash(payload.as_bytes()) == digest,
                "Investigation hash mismatch"
            );
            let value: Value = serde_json::from_str(&payload)?;
            ensure!(
                value["id"] == id && value["revision"] == revision,
                "Investigation identity mismatch"
            );
            Ok(Record {
                id: id.into(),
                revision,
                state: serde_json::from_value(value["state"].clone())?,
                hash: digest,
                updated_at: at,
            })
        })
        .transpose()
    }
    pub fn investigations(&self) -> Result<Vec<Record>> {
        let c = self.connect()?;
        let mut stmt =
            c.prepare("SELECT id FROM investigations ORDER BY updated_at DESC LIMIT 200")?;
        let ids = stmt
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        ids.iter()
            .map(|id| self.investigation(id)?.context("Investigation disappeared"))
            .collect()
    }
    pub fn edit_investigation(
        &self,
        id: &str,
        expected: Option<u64>,
        actor: &str,
        action: &str,
        args: Value,
        update: impl FnOnce(&mut State) -> Result<Value>,
    ) -> Result<Record> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let (revision,previous,payload): (u64,String,String) = tx.query_row("SELECT i.revision,i.hash,r.payload FROM investigations i JOIN investigation_revisions r ON r.id=i.id AND r.revision=i.revision WHERE i.id=?1",[id],|r| Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
        ensure!(
            expected.is_none_or(|e| e == revision),
            "Stale revision; reload before editing"
        );
        ensure!(
            hash(payload.as_bytes()) == previous,
            "Investigation hash mismatch"
        );
        let value: Value = serde_json::from_str(&payload)?;
        let mut state: State = serde_json::from_value(value["state"].clone())?;
        let observation = update(&mut state)?;
        // Enforce append-only original observations even if a future action handler is mistaken.
        for (key, current) in [
            ("sources", &state.sources),
            ("searches", &state.searches),
            ("documents", &state.documents),
        ] {
            let original = value["state"][key]
                .as_array()
                .context("Missing observation inventory")?;
            ensure!(
                current.starts_with(original),
                "Original {key} observations cannot change"
            );
        }
        let original_exclusions: Vec<crate::investigation_model::Exclusion> =
            serde_json::from_value(value["state"]["exclusions"].clone())?;
        ensure!(
            serde_json::to_value(
                &state.exclusions[..original_exclusions.len().min(state.exclusions.len())]
            )? == serde_json::to_value(original_exclusions)?,
            "Exclusion and restoration history cannot change"
        );
        let prior_usage = &value["state"]["usage"];
        for key in [
            "searches",
            "opens",
            "model_calls",
            "actions",
            "tokens",
            "unknown_usage",
            "elapsed_seconds",
            "recoveries",
        ] {
            ensure!(
                serde_json::to_value(&state.usage)?[key].as_u64() >= prior_usage[key].as_u64(),
                "Consumed {key} cannot be refunded"
            );
        }
        state.last_observation = observation.clone();
        let at = now();
        let next = revision + 1;
        let payload = serde_json::to_string(
            &json!({"id":id,"revision":next,"at":at,"actor":actor,"action":action,"arguments":args,"observation":observation,"previous_hash":previous,"state":state}),
        )?;
        let digest = hash(payload.as_bytes());
        tx.execute(
            "INSERT INTO investigation_revisions VALUES(?1,?2,?3,?4)",
            params![id, next, payload, digest],
        )?;
        tx.execute(
            "UPDATE investigations SET revision=?2,hash=?3,updated_at=?4 WHERE id=?1",
            params![id, next, digest, at],
        )?;
        tx.commit()?;
        Ok(Record {
            id: id.into(),
            revision: next,
            state,
            hash: digest,
            updated_at: at,
        })
    }
    /// Verify a new ledger suffix anchored to the previously delivered revision.
    pub fn investigation_activity(
        &self,
        id: &str,
        after: Option<u64>,
        through: u64,
    ) -> Result<Vec<Value>> {
        let c = self.connect()?;
        let mut previous = if let Some(revision) = after {
            ensure!(
                revision <= through,
                "Activity cursor is ahead of the saved revision"
            );
            c.query_row(
                "SELECT hash FROM investigation_revisions WHERE id=?1 AND revision=?2",
                params![id, revision],
                |r| r.get::<_, String>(0),
            )?
        } else {
            "GENESIS-RESEARCH".into()
        };
        let first = after.map_or(0, |n| n + 1);
        let mut stmt = c.prepare("SELECT payload,hash FROM investigation_revisions WHERE id=?1 AND revision>=?2 AND revision<=?3 ORDER BY revision")?;
        let rows = stmt
            .query_map(params![id, first, through], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        ensure!(
            rows.len() as u64 == through + 1 - first,
            "Activity ledger suffix is incomplete"
        );
        let mut out = vec![];
        for (index, (payload, digest)) in rows.into_iter().enumerate() {
            ensure!(
                hash(payload.as_bytes()) == digest,
                "Activity history hash mismatch"
            );
            let mut row: Value = serde_json::from_str(&payload)?;
            ensure!(
                row["id"] == id
                    && row["revision"] == first + index as u64
                    && row["previous_hash"] == previous,
                "Activity history chain mismatch"
            );
            row["hash"] = json!(digest);
            previous = digest;
            out.push(crate::investigation_activity::public_event(&row));
        }
        Ok(out)
    }
    pub fn investigation_history(&self, id: &str) -> Result<Vec<Value>> {
        let mut c = self.connect()?;
        let snapshot = c.transaction()?;
        Self::investigation_history_snapshot(id, &snapshot)
    }
    fn investigation_history_snapshot(id: &str, c: &rusqlite::Connection) -> Result<Vec<Value>> {
        let mut stmt = c.prepare(
            "SELECT payload,hash FROM investigation_revisions WHERE id=?1 ORDER BY revision",
        )?;
        let rows = stmt
            .query_map([id], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut previous = "GENESIS-RESEARCH".to_string();
        let mut out = vec![];
        for (revision, (payload, digest)) in rows.into_iter().enumerate() {
            ensure!(
                hash(payload.as_bytes()) == digest,
                "Research history hash mismatch"
            );
            let mut value: Value = serde_json::from_str(&payload)?;
            ensure!(
                value["id"] == id
                    && value["revision"] == revision
                    && value["previous_hash"] == previous,
                "Research history chain mismatch"
            );
            value["hash"] = json!(digest);
            value["canonical_payload"] = json!(payload);
            previous = digest;
            out.push(value);
        }
        // Terminal accounting or a user edit may commit while these rows are
        // verified. Read the head from the same snapshot as the ledger rows.
        let (head_revision, head_hash): (u64, String) = c
            .query_row(
                "SELECT revision,hash FROM investigations WHERE id=?1",
                [id],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .optional()?
            .context("Investigation not found")?;
        ensure!(
            head_hash == previous && out.len() as u64 == head_revision + 1,
            "Research history head mismatch"
        );
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::investigation_model::tests::state;

    #[test]
    fn history_snapshot_survives_later_commits_and_still_rejects_a_damaged_head() -> Result<()> {
        let root = tempfile::tempdir()?;
        let store = Store(root.path().join("snapshot.sqlite3"));
        store.init()?;
        store.init_investigations()?;
        let original = store.create_investigation("fixture", &state())?;
        let mut connection = store.connect()?;
        let snapshot = connection.transaction()?;
        // Establish a read snapshot before a second connection appends a row.
        let revision: u64 = snapshot.query_row(
            "SELECT revision FROM investigations WHERE id='fixture'",
            [],
            |r| r.get(0),
        )?;
        assert_eq!(revision, 0);
        store.edit_investigation(
            "fixture",
            Some(0),
            "system",
            "execution_end",
            json!({}),
            |_| Ok(json!({"saved_observations_retained":true})),
        )?;
        let history = Store::investigation_history_snapshot("fixture", &snapshot)?;
        assert_eq!(history.len(), 1);
        assert_eq!(history[0]["hash"], original.hash);
        assert_eq!(store.investigation_history("fixture")?.len(), 2);

        store.connect()?.execute(
            "UPDATE investigations SET hash='damaged' WHERE id='fixture'",
            [],
        )?;
        assert!(Store::investigation_history_snapshot("fixture", &snapshot).is_ok());
        assert!(store.investigation_history("fixture").is_err());
        Ok(())
    }

    #[test]
    fn activity_suffix_reconnect_is_ordered_bounded_and_checks_original_bytes() -> Result<()> {
        let root = tempfile::tempdir()?;
        let store = Store(root.path().join("activity.sqlite3"));
        store.init()?;
        store.init_investigations()?;
        store.create_investigation("fixture", &state())?;
        for n in 1..=3 {
            store.edit_investigation(
                "fixture",
                Some(n - 1),
                "model",
                "write_report_section",
                json!({}),
                |_| Ok(json!({"saved_section":n-1,"section_count":n})),
            )?;
        }
        let first = store.investigation_activity("fixture", None, 1)?;
        let rest = store.investigation_activity("fixture", Some(1), 3)?;
        assert_eq!(first.len(), 2);
        assert_eq!(
            rest.iter()
                .map(|r| r["revision"].as_u64().unwrap())
                .collect::<Vec<_>>(),
            vec![2, 3]
        );
        assert_eq!(first[1]["hash"], rest[0]["previous_hash"]);
        assert!(
            rest.iter()
                .all(|r| r.get("state").is_none() && r.get("arguments").is_none())
        );
        assert!(
            store
                .investigation_activity("fixture", Some(3), 3)?
                .is_empty()
        );
        assert!(store.investigation_activity("fixture", Some(4), 3).is_err());
        store.connect()?.execute_batch("DROP TRIGGER immutable_investigation_update; UPDATE investigation_revisions SET payload='{}' WHERE revision=2;")?;
        assert!(store.investigation_activity("fixture", Some(1), 3).is_err());
        Ok(())
    }

    #[test]
    fn ledger_is_append_only_optimistic_and_restart_preserves_consumed_attempts() -> Result<()> {
        let root = tempfile::tempdir()?;
        let store = Store(root.path().join("fixture.sqlite3"));
        store.init()?;
        store.init_investigations()?;
        store.create(
            "legacy-fixture",
            &json!({"source":"synthetic"}),
            "legacy-hash",
        )?;
        store.create_investigation("fixture", &state())?;
        store.edit_investigation(
            "fixture",
            Some(0),
            "user",
            "fixture_reservation",
            json!({}),
            |s| {
                s.status = "running".into();
                s.usage.searches = 1;
                s.pending_operation = Some(
                    json!({"kind":"search","branch":s.plan.branches[0],"at":"fixture timestamp"}),
                );
                Ok(json!({"attempt_consumed":true}))
            },
        )?;
        assert!(
            store
                .edit_investigation("fixture", Some(0), "user", "stale", json!({}), |_| Ok(
                    json!({})
                ))
                .is_err()
        );
        assert!(
            store
                .edit_investigation("fixture", None, "tool", "refund", json!({}), |s| {
                    s.usage.searches = 0;
                    Ok(json!({}))
                })
                .is_err()
        );
        assert!(
            store
                .connect()?
                .execute("UPDATE investigation_revisions SET hash='changed'", [])
                .is_err()
        );
        assert!(
            store
                .connect()?
                .execute("DELETE FROM investigation_revisions", [])
                .is_err()
        );
        store.init_investigations()?;
        let row = store.investigation("fixture")?.unwrap();
        assert_eq!(row.state.status, "interrupted");
        assert_eq!(row.state.usage.searches, 1);
        assert_eq!(row.state.searches.len(), 1);
        assert_eq!(row.state.searches[0]["status"], "unavailable");
        assert!(
            store
                .edit_investigation("fixture", None, "tool", "rewrite_search", json!({}), |s| {
                    s.searches.clear();
                    Ok(json!({}))
                })
                .is_err()
        );
        let history = store.investigation_history("fixture")?;
        assert_eq!(history.len(), 3);
        assert_eq!(history[1]["state"]["status"], "running");
        assert!(history[0]["canonical_payload"].is_string());
        assert_eq!(
            store.get("legacy-fixture")?.unwrap().plan_sha256,
            "legacy-hash"
        );
        // Bypass the trigger only inside this owned fixture to prove chain detection.
        store.connect()?.execute_batch("DROP TRIGGER immutable_investigation_update; UPDATE investigation_revisions SET payload='{}' WHERE revision=0;")?;
        assert!(store.investigation_history("fixture").is_err());
        Ok(())
    }
}
