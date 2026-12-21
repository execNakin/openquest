use crate::gates::hash;
use anyhow::{Context, Result, ensure};
use chrono::Utc;
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};
use serde::Serialize;
use serde_json::{Value, json};
use std::{path::PathBuf, time::Duration};

#[derive(Clone)]
pub struct Store(pub PathBuf);

#[derive(Serialize)]
pub struct Run {
    pub id: String,
    pub status: String,
    pub stage: String,
    pub plan: Value,
    pub plan_sha256: String,
    pub registry_sha256: Option<String>,
    pub holdout_used: bool,
    pub created_at: String,
    pub updated_at: String,
    pub error: Option<String>,
    pub result: Option<Value>,
}

#[derive(Serialize)]
pub struct Search {
    pub id: String,
    pub status: String,
    pub plan: Value,
    pub plan_sha256: String,
    pub result_sha256: Option<String>,
    pub created_at: String,
    pub error: Option<String>,
}

#[derive(Serialize)]
pub struct AgentMessage {
    pub id: String,
    pub kind: String,
    pub text: String,
    pub status: String,
    pub created_at: String,
    pub delivered_round: Option<u64>,
    pub response: Option<Value>,
}

fn now() -> String {
    Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Millis, true)
}

impl Store {
    pub(crate) fn connect(&self) -> Result<Connection> {
        let c = Connection::open(&self.0)?;
        c.busy_timeout(Duration::from_secs(5))?;
        Ok(c)
    }
    pub fn init(&self) -> Result<()> {
        self.connect()?.execute_batch(
            "PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY,status TEXT NOT NULL,stage TEXT NOT NULL,plan TEXT NOT NULL,
            plan_sha TEXT NOT NULL,registry_sha TEXT,holdout_used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL,error TEXT,result TEXT);
        CREATE TABLE IF NOT EXISTS events (
            run_id TEXT NOT NULL,seq INTEGER NOT NULL,payload TEXT NOT NULL,hash TEXT NOT NULL,
            PRIMARY KEY(run_id,seq));
        CREATE TABLE IF NOT EXISTS literature_searches (
            id TEXT PRIMARY KEY,status TEXT NOT NULL,plan TEXT NOT NULL,
            plan_sha TEXT NOT NULL,result_sha TEXT,created_at TEXT NOT NULL,error TEXT);
        CREATE TABLE IF NOT EXISTS agent_controls (
            run_id TEXT PRIMARY KEY,stop_requested INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS agent_messages (
            id TEXT PRIMARY KEY,run_id TEXT NOT NULL,kind TEXT NOT NULL,text TEXT NOT NULL,
            status TEXT NOT NULL,created_at TEXT NOT NULL,delivered_round INTEGER,response TEXT);
        CREATE INDEX IF NOT EXISTS agent_message_run ON agent_messages(run_id,created_at);",
        )?;
        self.connect()?.execute(
            "UPDATE agent_messages SET status='failed',response=?1 WHERE status IN ('queued','answering') AND kind='question'",
            [serde_json::to_string(&json!({"error":"Server interrupted during answer"}))?],
        )?;
        self.connect()?.execute(
            "UPDATE literature_searches SET status='failed',error='Server interrupted during search; start a new search.' WHERE status='searching'",
            [],
        )?;
        let interrupted: Vec<String> = {
            let c = self.connect()?;
            let mut s = c.prepare("SELECT id FROM runs WHERE status='running'")?;
            s.query_map([], |r| r.get(0))?
                .collect::<rusqlite::Result<_>>()?
        };
        for id in interrupted {
            self.connect()?.execute("UPDATE agent_messages SET status='undelivered' WHERE run_id=?1 AND kind='steer' AND status='queued'",[&id])?;
            self.finish(
                &id,
                "failed",
                None,
                Some("Server interrupted. Holdout permits are never silently reopened."),
            )?;
            self.event(
                &id,
                "report",
                "VALIDATOR",
                "Run interrupted; marked failed on restart",
                json!({}),
            )?;
        }
        Ok(())
    }
    pub fn create(&self, id: &str, plan: &Value, sha: &str) -> Result<()> {
        let timestamp = now();
        self.connect()?.execute(
            "INSERT INTO runs(id,status,stage,plan,plan_sha,created_at,updated_at)
            VALUES (?1,'awaiting_approval','authorize',?2,?3,?4,?4)",
            params![id, serde_json::to_string(plan)?, sha, timestamp],
        )?;
        self.event(
            id,
            "authorize",
            "CHIEF SCIENTIST",
            "Research plan prepared; waiting for human approval",
            json!({"plan_sha256":sha}),
        )?;
        Ok(())
    }
    pub fn create_search(&self, id: &str, plan: &Value, sha: &str) -> Result<()> {
        self.connect()?.execute(
            "INSERT INTO literature_searches(id,status,plan,plan_sha,created_at) VALUES(?1,'searching',?2,?3,?4)",
            params![id, serde_json::to_string(plan)?, sha, now()],
        )?;
        Ok(())
    }
    pub fn finish_search(
        &self,
        id: &str,
        status: &str,
        sha: Option<&str>,
        error: Option<&str>,
    ) -> Result<()> {
        let changed = self.connect()?.execute(
            "UPDATE literature_searches SET status=?2,result_sha=?3,error=?4 WHERE id=?1 AND status='searching'",
            params![id, status, sha, error],
        )?;
        ensure!(changed == 1, "Search is no longer active");
        Ok(())
    }
    pub fn get_search(&self, id: &str) -> Result<Option<Search>> {
        let row = self.connect()?.query_row(
            "SELECT id,status,plan,plan_sha,result_sha,created_at,error FROM literature_searches WHERE id=?1",
            [id],
            |r| Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,
                r.get::<_,String>(3)?,r.get::<_,Option<String>>(4)?,r.get::<_,String>(5)?,r.get::<_,Option<String>>(6)?)),
        ).optional()?;
        row.map(|r| {
            Ok(Search {
                id: r.0,
                status: r.1,
                plan: serde_json::from_str(&r.2)?,
                plan_sha256: r.3,
                result_sha256: r.4,
                created_at: r.5,
                error: r.6,
            })
        })
        .transpose()
    }
    pub fn list_searches(&self) -> Result<Vec<Search>> {
        let c = self.connect()?;
        let mut s =
            c.prepare("SELECT id FROM literature_searches ORDER BY created_at DESC LIMIT 30")?;
        let ids = s
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        ids.iter()
            .map(|id| self.get_search(id)?.context("Search disappeared"))
            .collect()
    }
    pub fn get(&self, id: &str) -> Result<Option<Run>> {
        let c = self.connect()?;
        let row=c.query_row("SELECT id,status,stage,plan,plan_sha,registry_sha,holdout_used,created_at,updated_at,error,result FROM runs WHERE id=?1",[id],|r| {
            Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?,
                r.get::<_,String>(4)?,r.get::<_,Option<String>>(5)?,r.get::<_,bool>(6)?,r.get::<_,String>(7)?,
                r.get::<_,String>(8)?,r.get::<_,Option<String>>(9)?,r.get::<_,Option<String>>(10)?))
        }).optional()?;
        row.map(|r| {
            Ok(Run {
                id: r.0,
                status: r.1,
                stage: r.2,
                plan: serde_json::from_str(&r.3)?,
                plan_sha256: r.4,
                registry_sha256: r.5,
                holdout_used: r.6,
                created_at: r.7,
                updated_at: r.8,
                error: r.9,
                result: r.10.map(|s| serde_json::from_str(&s)).transpose()?,
            })
        })
        .transpose()
    }
    pub fn list(&self) -> Result<Vec<Run>> {
        let c = self.connect()?;
        let mut s = c.prepare("SELECT id FROM runs ORDER BY created_at DESC LIMIT 100")?;
        let ids = s
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        ids.iter()
            .map(|id| self.get(id)?.context("Run disappeared"))
            .collect()
    }
    pub fn approve(&self, id: &str) -> Result<()> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let n=tx.execute("UPDATE runs SET status='running',updated_at=?2 WHERE id=?1 AND status='awaiting_approval'",params![id,now()])?;
        ensure!(n == 1, "Run already approved, completed, or unavailable");
        let sha: String =
            tx.query_row("SELECT plan_sha FROM runs WHERE id=?1", [id], |r| r.get(0))?;
        Self::event_tx(
            &tx,
            id,
            "authorize",
            "APPROVAL",
            "Plan approval received through the local API",
            json!({"plan_sha256":sha,"identity_verified":false}),
        )?;
        tx.commit()?;
        Ok(())
    }
    pub fn registry(&self, id: &str, sha: &str) -> Result<()> {
        let n=self.connect()?.execute("UPDATE runs SET registry_sha=?2,updated_at=?3 WHERE id=?1 AND status='running' AND registry_sha IS NULL AND holdout_used=0",params![id,sha,now()])?;
        ensure!(
            n == 1,
            "Candidate registry is already frozen or run is not active"
        );
        Ok(())
    }
    pub fn consume_holdout(&self, id: &str) -> Result<()> {
        let n=self.connect()?.execute("UPDATE runs SET holdout_used=1,updated_at=?2 WHERE id=?1 AND status='running' AND registry_sha IS NOT NULL AND holdout_used=0",params![id,now()])?;
        ensure!(
            n == 1,
            "Holdout requires a frozen registry and can be consumed only once"
        );
        Ok(())
    }
    pub fn request_stop(&self, id: &str) -> Result<()> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let active: bool =
            tx.query_row("SELECT status='running' FROM runs WHERE id=?1", [id], |r| {
                r.get(0)
            })?;
        ensure!(active, "Only an active investigation can be stopped");
        tx.execute("INSERT INTO agent_controls(run_id,stop_requested) VALUES(?1,1) ON CONFLICT(run_id) DO UPDATE SET stop_requested=1", [id])?;
        Self::event_tx(
            &tx,
            id,
            "stop_requested",
            "USER",
            "User requested a stop at the next tool boundary",
            json!({}),
        )?;
        tx.commit()?;
        Ok(())
    }
    pub fn stop_requested(&self, id: &str) -> Result<bool> {
        Ok(self
            .connect()?
            .query_row(
                "SELECT stop_requested FROM agent_controls WHERE run_id=?1",
                [id],
                |r| r.get(0),
            )
            .optional()?
            .unwrap_or(false))
    }
    pub fn add_message(&self, id: &str, message_id: &str, kind: &str, text: &str) -> Result<()> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let status: String =
            tx.query_row("SELECT status FROM runs WHERE id=?1", [id], |r| r.get(0))?;
        ensure!(
            kind == "question" || kind == "steer",
            "Unknown message kind"
        );
        ensure!(
            kind != "steer" || status == "running",
            "Steering requires a running investigation"
        );
        if kind == "steer" {
            let stopped: bool = tx.query_row(
                "SELECT COALESCE((SELECT stop_requested FROM agent_controls WHERE run_id=?1),0)",
                [id],
                |r| r.get(0),
            )?;
            ensure!(!stopped, "Investigation is already stopping");
        }
        let count: u64 = tx.query_row(
            "SELECT COUNT(*) FROM agent_messages WHERE run_id=?1",
            [id],
            |r| r.get(0),
        )?;
        ensure!(
            count < 40,
            "This investigation has reached its 40-message limit"
        );
        if kind == "question" {
            let active: u64 = tx.query_row("SELECT COUNT(*) FROM agent_messages WHERE run_id=?1 AND status IN ('queued','answering') AND kind='question'", [id], |r| r.get(0))?;
            ensure!(
                active == 0,
                "A question is already being answered for this investigation"
            );
        }
        tx.execute("INSERT INTO agent_messages(id,run_id,kind,text,status,created_at) VALUES(?1,?2,?3,?4,'queued',?5)", params![message_id,id,kind,text,now()])?;
        if kind == "steer" {
            Self::event_tx(
                &tx,
                id,
                "steering_queued",
                "USER",
                "Queued user steering for the next planner boundary",
                json!({"message_id":message_id}),
            )?;
        }
        tx.commit()?;
        Ok(())
    }
    pub fn messages(&self, id: &str) -> Result<Vec<AgentMessage>> {
        let c = self.connect()?;
        let mut s = c.prepare("SELECT id,kind,text,status,created_at,delivered_round,response FROM agent_messages WHERE run_id=?1 ORDER BY created_at,rowid")?;
        let rows = s
            .query_map([id], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                    r.get::<_, String>(4)?,
                    r.get::<_, Option<u64>>(5)?,
                    r.get::<_, Option<String>>(6)?,
                ))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        rows.into_iter()
            .map(|r| {
                Ok(AgentMessage {
                    id: r.0,
                    kind: r.1,
                    text: r.2,
                    status: r.3,
                    created_at: r.4,
                    delivered_round: r.5,
                    response: r.6.map(|v| serde_json::from_str(&v)).transpose()?,
                })
            })
            .collect()
    }
    pub fn deliver_hints(&self, id: &str, round: u64) -> Result<Vec<Value>> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let mut s = tx.prepare("SELECT id,text FROM agent_messages WHERE run_id=?1 AND kind='steer' AND delivered_round IS NULL ORDER BY created_at,rowid")?;
        let hints = s
            .query_map([id], |r| {
                Ok(json!({"id":r.get::<_,String>(0)?,"text":r.get::<_,String>(1)?}))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        drop(s);
        tx.execute("UPDATE agent_messages SET delivered_round=?2,status='delivered' WHERE run_id=?1 AND kind='steer' AND delivered_round IS NULL", params![id,round])?;
        tx.commit()?;
        Ok(hints)
    }
    pub fn answer_message(
        &self,
        message_id: &str,
        status: &str,
        response: Option<&Value>,
    ) -> Result<()> {
        self.connect()?.execute(
            "UPDATE agent_messages SET status=?2,response=?3 WHERE id=?1",
            params![
                message_id,
                status,
                response.map(serde_json::to_string).transpose()?
            ],
        )?;
        Ok(())
    }
    /// Commit terminal status and its final event together. Late steering/stop wins
    /// over a stale finish decision; neither can disappear between model and commit.
    pub fn finish_agent(
        &self,
        id: &str,
        status: &str,
        result: &Value,
        error: Option<&str>,
    ) -> Result<()> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        if status == "completed" {
            let pending: u64 = tx.query_row("SELECT COUNT(*) FROM agent_messages WHERE run_id=?1 AND kind='steer' AND delivered_round IS NULL", [id], |r| r.get(0))?;
            ensure!(
                pending == 0,
                "New steering arrived; planner must observe it before finishing"
            );
            let stopped: bool = tx.query_row(
                "SELECT COALESCE((SELECT stop_requested FROM agent_controls WHERE run_id=?1),0)",
                [id],
                |r| r.get(0),
            )?;
            ensure!(!stopped, "User stop requested");
        }
        let changed = tx.execute("UPDATE runs SET status=?2,updated_at=?3,result=?4,error=?5 WHERE id=?1 AND status='running'", params![id,status,now(),serde_json::to_string(result)?,error])?;
        ensure!(changed == 1, "Investigation is no longer running");
        tx.execute("UPDATE agent_messages SET status='undelivered' WHERE run_id=?1 AND kind='steer' AND status='queued'",[id])?;
        Self::event_tx(
            &tx,
            id,
            "report",
            "VALIDATOR",
            if status == "completed" {
                "Agent loop finished with independently verified evidence"
            } else {
                "Agent loop stopped; partial work and stopping reason retained"
            },
            result.clone(),
        )?;
        tx.commit()?;
        Ok(())
    }
    /// Linearize finish against new steering and stop requests before sealing files.
    pub fn complete_agent(
        &self,
        id: &str,
        prepare: impl FnOnce() -> Result<Value>,
    ) -> Result<Value> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let active: bool =
            tx.query_row("SELECT status='running' FROM runs WHERE id=?1", [id], |r| {
                r.get(0)
            })?;
        ensure!(active, "Investigation is no longer running");
        let pending: u64 = tx.query_row("SELECT COUNT(*) FROM agent_messages WHERE run_id=?1 AND kind='steer' AND delivered_round IS NULL", [id], |r|r.get(0))?;
        ensure!(
            pending == 0,
            "New steering arrived; planner must observe it before finishing"
        );
        let stopped: bool = tx.query_row(
            "SELECT COALESCE((SELECT stop_requested FROM agent_controls WHERE run_id=?1),0)",
            [id],
            |r| r.get(0),
        )?;
        ensure!(!stopped, "User stop requested");
        let result = prepare()?;
        tx.execute(
            "UPDATE runs SET status='completed',updated_at=?2,result=?3,error=NULL WHERE id=?1",
            params![id, now(), serde_json::to_string(&result)?],
        )?;
        Self::event_tx(
            &tx,
            id,
            "report",
            "VALIDATOR",
            "Agent loop finished with independently verified evidence",
            result.clone(),
        )?;
        tx.commit()?;
        Ok(result)
    }
    pub fn event(
        &self,
        id: &str,
        stage: &str,
        actor: &str,
        message: &str,
        details: Value,
    ) -> Result<()> {
        let mut c = self.connect()?;
        let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
        Self::event_tx(&tx, id, stage, actor, message, details)?;
        tx.commit()?;
        Ok(())
    }
    fn event_tx(
        tx: &rusqlite::Transaction<'_>,
        id: &str,
        stage: &str,
        actor: &str,
        message: &str,
        details: Value,
    ) -> Result<()> {
        let last = tx
            .query_row(
                "SELECT seq,hash FROM events WHERE run_id=?1 ORDER BY seq DESC LIMIT 1",
                [id],
                |r| Ok((r.get::<_, usize>(0)?, r.get::<_, String>(1)?)),
            )
            .optional()?;
        let (seq, previous) = last
            .map(|(n, h)| (n + 1, h))
            .unwrap_or((0, String::from("GENESIS")));
        let at = now();
        let payload =
            serde_json::to_string(&json!({"seq":seq,"at":at,"stage":stage,"actor":actor,
            "message":message,"details":details,"previous_hash":previous}))?;
        let digest = hash(payload.as_bytes());
        tx.execute(
            "INSERT INTO events(run_id,seq,payload,hash) VALUES(?1,?2,?3,?4)",
            params![id, seq, payload, digest],
        )?;
        tx.execute(
            "UPDATE runs SET stage=?2,updated_at=?3 WHERE id=?1",
            params![id, stage, at],
        )?;
        Ok(())
    }
    pub fn events(&self, id: &str) -> Result<Vec<Value>> {
        let c = self.connect()?;
        let mut s = c.prepare("SELECT payload,hash FROM events WHERE run_id=?1 ORDER BY seq")?;
        let rows = s
            .query_map([id], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut previous = String::from("GENESIS");
        let mut output = vec![];
        for (seq, (payload, digest)) in rows.into_iter().enumerate() {
            ensure!(
                hash(payload.as_bytes()) == digest,
                "Audit event hash mismatch"
            );
            let mut v: Value = serde_json::from_str(&payload)?;
            ensure!(
                v["seq"] == seq && v["previous_hash"] == previous,
                "Audit chain is broken"
            );
            v["hash"] = json!(digest);
            v["canonical_payload"] = json!(payload);
            previous = digest;
            output.push(v);
        }
        Ok(output)
    }
    pub fn finish(
        &self,
        id: &str,
        status: &str,
        result: Option<&Value>,
        error: Option<&str>,
    ) -> Result<()> {
        self.connect()?.execute(
            "UPDATE runs SET status=?2,updated_at=?3,result=?4,error=?5 WHERE id=?1",
            params![
                id,
                status,
                now(),
                result.map(serde_json::to_string).transpose()?,
                error
            ],
        )?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn approval_status_and_evidence_are_committed_together() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store(dir.path().join("test.db"));
        store.init().unwrap();
        store.create("r", &json!({}), "frozen-plan").unwrap();
        store.approve("r").unwrap();
        assert_eq!(store.get("r").unwrap().unwrap().status, "running");
        let events = store.events("r").unwrap();
        let approval = events.last().unwrap();
        assert_eq!(approval["actor"], "APPROVAL");
        assert_eq!(approval["details"]["plan_sha256"], "frozen-plan");
        assert_eq!(approval["details"]["identity_verified"], false);
        assert!(store.approve("r").is_err());
        assert_eq!(store.events("r").unwrap().len(), events.len());
    }
    #[test]
    fn late_steering_and_stop_prevent_sealing_and_terminal_events_agree() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store(dir.path().join("test.db"));
        store.init().unwrap();
        store.create("r", &json!({}), "p").unwrap();
        store.approve("r").unwrap();
        store
            .add_message("r", "hint", "steer", "Explain limitations")
            .unwrap();
        assert!(
            store
                .complete_agent("r", || panic!("must reject before sealing"))
                .is_err()
        );
        let hints = store.deliver_hints("r", 3).unwrap();
        assert_eq!(hints.len(), 1);
        assert!(store.deliver_hints("r", 4).unwrap().is_empty());
        let result = json!({"verified":true,"outcome":"null"});
        store.complete_agent("r", || Ok(result.clone())).unwrap();
        assert_eq!(
            store.events("r").unwrap().last().unwrap()["details"],
            result
        );
        assert_eq!(store.get("r").unwrap().unwrap().result, Some(result));
        assert!(store.add_message("r", "late", "steer", "Too late").is_err());
        assert!(store.request_stop("r").is_err());
        store
            .add_message("r", "question", "question", "Explain the saved record")
            .unwrap();
        let event_count = store.events("r").unwrap().len();
        store
            .answer_message("question", "answered", Some(&json!({"answer":"Synthetic"})))
            .unwrap();
        assert_eq!(store.events("r").unwrap().len(), event_count);
        store.create("stop", &json!({}), "p").unwrap();
        store.approve("stop").unwrap();
        store.request_stop("stop").unwrap();
        assert!(
            store
                .complete_agent("stop", || panic!("must reject before sealing"))
                .is_err()
        );
        assert!(
            store
                .add_message("stop", "hint2", "steer", "Too late")
                .is_err()
        );
    }
    #[test]
    fn question_restart_is_explicit_and_pending_steering_is_not_lost() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store(dir.path().join("test.db"));
        store.init().unwrap();
        store.create("r", &json!({}), "p").unwrap();
        store.approve("r").unwrap();
        store
            .add_message("r", "q", "question", "What is running?")
            .unwrap();
        assert!(
            store
                .add_message("r", "q2", "question", "Another pending question")
                .is_err()
        );
        store
            .add_message("r", "s", "steer", "Inspect the evidence")
            .unwrap();
        store.init().unwrap();
        let messages = store.messages("r").unwrap();
        assert_eq!(messages[0].status, "failed");
        assert!(messages[0].response.as_ref().unwrap()["error"].is_string());
        assert_eq!(messages[1].status, "undelivered");
    }
    #[test]
    fn search_restart_preserves_results_and_closes_only_active_work() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store(dir.path().join("test.db"));
        store.init().unwrap();
        store
            .create_search("finished", &json!({"condition":"asthma"}), "p")
            .unwrap();
        store
            .finish_search("finished", "partial", Some("r"), None)
            .unwrap();
        assert!(
            store
                .finish_search("finished", "ok", Some("changed"), None)
                .is_err()
        );
        store.create_search("interrupted", &json!({}), "q").unwrap();
        store.init().unwrap();
        let finished = store.get_search("finished").unwrap().unwrap();
        assert_eq!(finished.status, "partial");
        assert_eq!(finished.result_sha256.as_deref(), Some("r"));
        assert_eq!(
            store.get_search("interrupted").unwrap().unwrap().status,
            "failed"
        );
    }
    #[test]
    fn restart_cannot_reopen_consumed_holdout() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store(dir.path().join("test.db"));
        store.init().unwrap();
        store.create("interrupted", &json!({}), "p").unwrap();
        store.approve("interrupted").unwrap();
        store.registry("interrupted", "r").unwrap();
        store.consume_holdout("interrupted").unwrap();
        let reopened = Store(store.0.clone());
        reopened.init().unwrap();
        let run = reopened.get("interrupted").unwrap().unwrap();
        assert_eq!(run.status, "failed");
        assert!(run.holdout_used);
        assert!(reopened.approve("interrupted").is_err());
        assert!(reopened.consume_holdout("interrupted").is_err());
    }
    #[test]
    fn holdout_requires_lock_and_is_single_use() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store(dir.path().join("test.db"));
        store.init().unwrap();
        store.create("test", &json!({}), "p").unwrap();
        assert!(store.consume_holdout("test").is_err());
        store.approve("test").unwrap();
        assert!(store.approve("test").is_err());
        assert!(store.consume_holdout("test").is_err());
        store.registry("test", "r").unwrap();
        assert!(store.registry("test", "new").is_err());
        store.consume_holdout("test").unwrap();
        assert!(store.consume_holdout("test").is_err());
        assert!(store.get("test").unwrap().unwrap().holdout_used);
    }
    #[test]
    fn event_tampering_is_detected() {
        let dir = tempfile::tempdir().unwrap();
        let s = Store(dir.path().join("test.db"));
        s.init().unwrap();
        s.create("r", &json!({}), "p").unwrap();
        s.event("r", "plan", "validator", "freeze", json!({}))
            .unwrap();
        assert_eq!(s.events("r").unwrap().len(), 2);
        s.connect()
            .unwrap()
            .execute("UPDATE events SET payload='{}' WHERE seq=0", [])
            .unwrap();
        assert!(s.events("r").is_err());
    }
    #[test]
    fn concurrent_permits_have_one_winner() {
        let dir = tempfile::tempdir().unwrap();
        let s = Store(dir.path().join("test.db"));
        s.init().unwrap();
        s.create("r", &json!({}), "p").unwrap();
        s.approve("r").unwrap();
        s.registry("r", "x").unwrap();
        let threads: Vec<_> = (0..8)
            .map(|_| {
                let st = s.clone();
                std::thread::spawn(move || st.consume_holdout("r").is_ok())
            })
            .collect();
        assert_eq!(
            threads
                .into_iter()
                .filter_map(|t| t.join().ok())
                .filter(|v| *v)
                .count(),
            1
        );
    }
}
