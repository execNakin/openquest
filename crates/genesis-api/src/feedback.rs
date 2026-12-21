//! Local feedback with a server-only Discord webhook and one delivery attempt per ID.
use crate::{ApiError, ApiResult, App, gates};
use anyhow::{Result, ensure};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use chrono::Utc;
use reqwest::{Client, Url};
use rusqlite::{OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{sync::Arc, time::Duration};
use tokio::sync::Semaphore;
use uuid::Uuid;

#[derive(Clone)]
pub struct Service {
    webhook: Option<Url>,
    client: Client,
    slots: Arc<Semaphore>,
}

impl Service {
    pub fn new(webhook: Option<&str>) -> Result<Self> {
        let webhook = match webhook.filter(|s| !s.trim().is_empty()) {
            Some(value) => match webhook_url(value.trim()) {
                Ok(url) => Some(url),
                Err(_) => {
                    tracing::warn!("Discord feedback disabled: invalid webhook configuration");
                    None
                }
            },
            None => None,
        };
        Ok(Self {
            webhook,
            client: Client::builder()
                .connect_timeout(Duration::from_secs(4))
                .timeout(Duration::from_secs(10))
                .redirect(reqwest::redirect::Policy::none())
                .build()?,
            slots: Arc::new(Semaphore::new(2)),
        })
    }
}

fn webhook_url(value: &str) -> Result<Url> {
    // Errors intentionally exclude the URL, which contains the webhook token.
    let url = Url::parse(value).map_err(|_| anyhow::anyhow!("Invalid Discord webhook"))?;
    let segments: Vec<_> = url.path().split('/').filter(|s| !s.is_empty()).collect();
    ensure!(
        url.scheme() == "https"
            && matches!(url.host_str(), Some("discord.com" | "discordapp.com"))
            && url.username().is_empty()
            && url.password().is_none()
            && url.port().is_none()
            && url.query().is_none()
            && url.fragment().is_none()
            && segments.len() == 4
            && segments[0] == "api"
            && segments[1] == "webhooks"
            && !segments[2].is_empty()
            && segments[2].bytes().all(|b| b.is_ascii_digit())
            && !segments[3].is_empty()
            && segments[3].len() <= 200
            && segments[3]
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_'),
        "Invalid Discord webhook"
    );
    Ok(url)
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum FlirtAnswer {
    Yes,
    No,
    Maybe,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Submission {
    submission_id: String,
    name: String,
    rating: u8,
    message: String,
    #[serde(default)]
    flirt_answer: Option<FlirtAnswer>,
    #[serde(default)]
    experience: Option<Experience>,
}

#[derive(Serialize)]
struct Feedback {
    name: String,
    rating: u8,
    message: String,
    flirt_answer: Option<FlirtAnswer>,
    // Omitting this on legacy submissions preserves their stored request hashes.
    #[serde(skip_serializing_if = "Option::is_none")]
    experience: Option<Experience>,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Purpose {
    Learn,
    Coursework,
    Research,
    Ideas,
    Evidence,
    Exploring,
    Other,
}

impl Purpose {
    fn label(&self) -> &'static str {
        match self {
            Self::Learn => "เรียนรู้เรื่องใหม่",
            Self::Coursework => "ทำรายงาน / โครงงาน",
            Self::Research => "วางแผนงานวิจัย",
            Self::Ideas => "หาและเปรียบเทียบไอเดีย",
            Self::Evidence => "ค้นและตรวจหลักฐาน",
            Self::Exploring => "ทดลองใช้ระบบ",
            Self::Other => "อื่น ๆ",
        }
    }
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Feature {
    Search,
    Ideas,
    Nemesis,
    Proposal,
    Report,
    EvidenceChat,
    Export,
    Simulation,
}

impl Feature {
    fn label(&self) -> &'static str {
        match self {
            Self::Search => "ค้นและอ่านหลักฐาน",
            Self::Ideas => "สร้างและเปรียบเทียบไอเดีย",
            Self::Nemesis => "คำวิจารณ์ NEMESIS",
            Self::Proposal => "ข้อเสนองานวิจัย",
            Self::Report => "รายงานและอ้างอิง",
            Self::EvidenceChat => "ถามเกี่ยวกับงาน / หลักฐาน",
            Self::Export => "ส่งออกงาน",
            Self::Simulation => "ส่วนเสริมวิเคราะห์จำลอง",
        }
    }
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Outcome {
    NotTried,
    InProgress,
    Stopped,
    Partial,
    UsefulAfterEdits,
    MetGoal,
    NotUseful,
}

impl Outcome {
    fn label(&self) -> &'static str {
        match self {
            Self::NotTried => "ยังไม่ได้สร้างผลงาน",
            Self::InProgress => "กำลังรอ / ยังทำอยู่",
            Self::Stopped => "งานหยุดหรือทำต่อไม่ได้",
            Self::Partial => "ได้งานบางส่วน",
            Self::UsefulAfterEdits => "นำไปใช้ต่อได้หลังตรวจและแก้ไข",
            Self::MetGoal => "ได้ผลงานตรงเป้าหมาย",
            Self::NotUseful => "ผลงานยังไม่ช่วยตามที่ต้องการ",
        }
    }
}

#[derive(Default, Deserialize, Serialize, PartialEq)]
#[serde(default, deny_unknown_fields)]
struct QualityRatings {
    relevance: Option<u8>,
    clarity: Option<u8>,
    sources: Option<u8>,
    ease: Option<u8>,
    speed: Option<u8>,
}

impl QualityRatings {
    fn entries(&self) -> [(&'static str, Option<u8>); 5] {
        [
            ("ตรงโจทย์", self.relevance),
            ("อธิบายชัดเจน", self.clarity),
            ("อ้างอิงช่วยตรวจต่อ", self.sources),
            ("ใช้งานง่าย", self.ease),
            ("ความเร็ว", self.speed),
        ]
    }
}

#[derive(Default, Deserialize, Serialize, PartialEq)]
#[serde(default, deny_unknown_fields)]
struct Experience {
    purposes: Vec<Purpose>,
    features: Vec<Feature>,
    task: String,
    outcome: Option<Outcome>,
    results: String,
    strengths: String,
    issues: String,
    ratings: QualityRatings,
}

fn valid_text(text: &str, minimum: usize, maximum: usize) -> bool {
    (minimum..=maximum).contains(&text.chars().count())
        && text.encode_utf16().count() <= maximum
        && !text
            .chars()
            .any(|c| c.is_control() && c != '\n' && c != '\t' && c != '\r')
}

fn public_feedback_only(text: &str) -> bool {
    let lower = text.to_lowercase();
    ![
        "patient record",
        "medical record",
        "personal genetic",
        "เวชระเบียน",
        "พันธุกรรมส่วนบุคคล",
    ]
    .iter()
    .any(|s| lower.contains(s))
}

fn unique<T: PartialEq>(values: &[T], maximum: usize) -> bool {
    values.len() <= maximum
        && values
            .iter()
            .enumerate()
            .all(|(index, value)| !values[..index].contains(value))
}

impl Experience {
    fn validate(mut self) -> Result<Option<Self>> {
        ensure!(
            unique(&self.purposes, 7) && unique(&self.features, 8),
            "Choose each purpose and feature at most once"
        );
        for (text, maximum) in [
            (&mut self.task, 300),
            (&mut self.results, 500),
            (&mut self.strengths, 300),
            (&mut self.issues, 500),
        ] {
            *text = text.trim().to_owned();
            ensure!(valid_text(text, 0, maximum), "Experience text is too long");
            ensure!(public_feedback_only(text), "Use public research only");
        }
        ensure!(
            self.ratings
                .entries()
                .iter()
                .all(|(_, rating)| rating.is_none_or(|v| (1..=5).contains(&v))),
            "Choose a rating from 1 to 5 or leave it unanswered"
        );
        Ok((self != Self::default()).then_some(self))
    }
}

fn special_name(name: &str) -> bool {
    matches!(
        name.trim().to_ascii_lowercase().as_str(),
        "suri" | "su" | "ri" | "ซูริ" | "bb" | "บีบี"
    )
}

fn validate(input: Submission) -> Result<(String, Feedback)> {
    let id = Uuid::parse_str(&input.submission_id)?.to_string();
    let name = input.name.trim().to_owned();
    let message = input.message.trim().to_owned();
    ensure!(
        (1..=80).contains(&name.chars().count()) && !name.chars().any(char::is_control),
        "Name must contain 1–80 characters"
    );
    ensure!(
        (1..=5).contains(&input.rating),
        "Choose a rating from 1 to 5"
    );
    ensure!(
        valid_text(&message, 5, 3000),
        "Feedback must contain 5–3000 characters"
    );
    for text in [&name, &message] {
        ensure!(
            public_feedback_only(text),
            "Patient records and personal genetic information are not accepted"
        );
    }
    // The server derives eligibility; a stale hidden answer cannot change mentions.
    let flirt_answer = if special_name(&name) {
        input.flirt_answer
    } else {
        None
    };
    let experience = input
        .experience
        .map(Experience::validate)
        .transpose()?
        .flatten();
    Ok((
        id,
        Feedback {
            name,
            rating: input.rating,
            message,
            flirt_answer,
            experience,
        },
    ))
}

fn discord_payload(id: &str, feedback: &Feedback) -> Value {
    let special = special_name(&feedback.name);
    let mut fields = vec![
        json!({"name":"ชื่อ","value":feedback.name,"inline":true}),
        json!({"name":"คะแนนการใช้งาน","value":format!("{} / 5", feedback.rating),"inline":true}),
    ];
    if special {
        let answer = match feedback.flirt_answer {
            Some(FlirtAnswer::Yes) => "ได้",
            Some(FlirtAnswer::No) => "ไม่ได้",
            Some(FlirtAnswer::Maybe) => "ขอคิดก่อน",
            None => "ไม่ระบุ",
        };
        fields.push(json!({"name":"จีบได้มั้ย","value":answer}));
    }
    if let Some(experience) = &feedback.experience {
        for (label, choices) in [
            (
                "ใช้ทำอะไร",
                experience
                    .purposes
                    .iter()
                    .map(Purpose::label)
                    .collect::<Vec<_>>(),
            ),
            (
                "ส่วนที่ลองใช้",
                experience
                    .features
                    .iter()
                    .map(Feature::label)
                    .collect::<Vec<_>>(),
            ),
        ] {
            if !choices.is_empty() {
                fields.push(json!({"name":label,"value":choices.join(" · ")}));
            }
        }
        if let Some(outcome) = &experience.outcome {
            fields.push(json!({"name":"ผลงานที่ได้รับ","value":outcome.label()}));
        }
        let ratings: Vec<_> = experience
            .ratings
            .entries()
            .iter()
            .filter_map(|(label, value)| value.map(|v| format!("{label}: {v} / 5")))
            .collect();
        if !ratings.is_empty() {
            fields.push(json!({"name":"คะแนนรายด้าน (เฉพาะที่ประเมิน)","value":ratings.join("\n")}));
        }
        for (label, text) in [
            ("โจทย์ที่ลองทำ", &experience.task),
            ("ผลงานเป็นอย่างไร", &experience.results),
            ("สิ่งที่ชอบ", &experience.strengths),
            ("ปัญหาที่พบ", &experience.issues),
        ] {
            if !text.is_empty() {
                fields.push(json!({"name":label,"value":text}));
            }
        }
    }
    json!({
        "content":if special {"@everyone"} else {""},
        "allowed_mentions":{"parse":if special {vec!["everyone"]} else {vec![]},"users":[],"roles":[],"replied_user":false},
        "embeds":[{"title":"OpenQuest · Feedback","description":feedback.message,"fields":fields,"footer":{"text":format!("Feedback ID: {id}")}}]
    })
}

pub fn init(app: &App) -> Result<()> {
    let connection = app.store.connect()?;
    connection.execute_batch(
        "CREATE TABLE IF NOT EXISTS feedback_submissions (
            id TEXT PRIMARY KEY,created_at TEXT NOT NULL,request TEXT NOT NULL,
            request_sha256 TEXT NOT NULL,status TEXT NOT NULL,error_code TEXT);
         CREATE TRIGGER IF NOT EXISTS feedback_request_immutable BEFORE UPDATE ON feedback_submissions
         WHEN NEW.id != OLD.id OR NEW.created_at != OLD.created_at OR NEW.request != OLD.request
         OR NEW.request_sha256 != OLD.request_sha256 OR OLD.status != 'pending'
         OR NEW.status NOT IN ('delivered','failed','unknown')
         BEGIN SELECT RAISE(ABORT,'Feedback delivery is final; no automatic retry'); END;"
    )?;
    connection.execute("UPDATE feedback_submissions SET status='unknown',error_code='server_interrupted' WHERE status='pending'", [])?;
    Ok(())
}

pub async fn config(State(app): State<App>) -> Json<Value> {
    Json(json!({"configured":app.feedback.webhook.is_some()}))
}

fn saved(connection: &rusqlite::Connection, id: &str) -> Result<Option<(String, Value)>> {
    Ok(connection.query_row(
        "SELECT request_sha256,status,error_code FROM feedback_submissions WHERE id=?1", [id],
        |row| Ok((row.get(0)?, json!({"id":id,"status":row.get::<_, String>(1)?,"error_code":row.get::<_, Option<String>>(2)?}))),
    ).optional()?)
}

pub async fn detail(State(app): State<App>, Path(id): Path<String>) -> ApiResult<Json<Value>> {
    let id = Uuid::parse_str(&id)
        .map_err(|_| ApiError(StatusCode::BAD_REQUEST, "Invalid feedback ID".into()))?
        .to_string();
    let (_, value) = saved(&app.store.connect()?, &id)?
        .ok_or(ApiError(StatusCode::NOT_FOUND, "Feedback not found".into()))?;
    Ok(Json(value))
}

pub async fn submit(
    State(app): State<App>,
    Json(input): Json<Submission>,
) -> ApiResult<(StatusCode, Json<Value>)> {
    let (id, feedback) = validate(input).map_err(|_| ApiError(StatusCode::UNPROCESSABLE_ENTITY, "Check name (1–80), ratings (1–5), feedback (5–3000) and optional experience field limits. No patient records or personal genetic information.".into()))?;
    let request = serde_json::to_string(&feedback)?;
    let sha = gates::hash(request.as_bytes());
    let existing = |record: (String, Value)| -> ApiResult<_> {
        if record.0 != sha {
            return Err(ApiError(
                StatusCode::CONFLICT,
                "This feedback ID was already used with different text".into(),
            ));
        }
        Ok((StatusCode::OK, Json(record.1)))
    };
    if let Some(record) = saved(&app.store.connect()?, &id)? {
        return existing(record);
    }
    let webhook = app.feedback.webhook.clone().ok_or(ApiError(
        StatusCode::SERVICE_UNAVAILABLE,
        "Discord feedback is not configured on this server".into(),
    ))?;
    let permit = app
        .feedback
        .slots
        .clone()
        .try_acquire_owned()
        .map_err(|_| {
            ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "Feedback delivery is busy. Try again shortly.".into(),
            )
        })?;
    {
        let mut connection = app.store.connect()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(anyhow::Error::from)?;
        if let Some(record) = saved(&transaction, &id)? {
            return existing(record);
        }
        transaction.execute("INSERT INTO feedback_submissions (id,created_at,request,request_sha256,status) VALUES (?1,?2,?3,?4,'pending')", params![id,Utc::now().to_rfc3339(),request,sha]).map_err(anyhow::Error::from)?;
        transaction.commit().map_err(anyhow::Error::from)?;
    }
    let returned = id.clone();
    tokio::spawn(async move {
        let _permit = permit;
        let (status, error) = deliver(
            &app.feedback.client,
            webhook,
            &discord_payload(&id, &feedback),
        )
        .await;
        // Never log the HTTP error: reqwest errors can contain the secret webhook URL.
        let result = app.store.connect().and_then(|connection| Ok(connection.execute("UPDATE feedback_submissions SET status=?1,error_code=?2 WHERE id=?3 AND status='pending'", params![status,error,id])?));
        if result.is_err() {
            tracing::error!(feedback_id=%id,"Could not save feedback delivery status; inspect local SQLite");
        }
    });
    Ok((
        StatusCode::ACCEPTED,
        Json(json!({"id":returned,"status":"pending","error_code":null})),
    ))
}

async fn deliver(
    client: &Client,
    mut webhook: Url,
    payload: &Value,
) -> (&'static str, Option<&'static str>) {
    webhook.query_pairs_mut().append_pair("wait", "true");
    match client.post(webhook).json(payload).send().await {
        Ok(response) if response.status().is_success() => ("delivered", None),
        Ok(response) if response.status().as_u16() == 429 => {
            ("failed", Some("discord_rate_limited"))
        }
        Ok(response) if response.status().is_server_error() => {
            ("unknown", Some("delivery_unconfirmed"))
        }
        Ok(_) => ("failed", Some("discord_rejected")),
        Err(_) => ("unknown", Some("delivery_unconfirmed")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(name: &str) -> Submission {
        Submission {
            submission_id: Uuid::new_v4().to_string(),
            name: name.into(),
            rating: 4,
            message: "Synthetic transport test only @everyone <@123> <@&456>".into(),
            flirt_answer: Some(FlirtAnswer::Yes),
            experience: None,
        }
    }

    #[test]
    fn names_control_question_and_mentions_only_on_the_server() {
        for name in ["suri", " SU ", "Ri", "ซูริ", "BB", "บีบี"] {
            let (id, feedback) = validate(input(name)).unwrap();
            let body = discord_payload(&id, &feedback);
            assert_eq!(body["content"], "@everyone");
            assert_eq!(body["allowed_mentions"]["parse"], json!(["everyone"]));
            assert_eq!(body["embeds"][0]["fields"][2]["name"], "จีบได้มั้ย");
        }
        for name in [
            "ordinary",
            "suri extra",
            "@everyone",
            "<@123>",
            "suri\u{200b}",
        ] {
            let (id, feedback) = validate(input(name)).unwrap();
            assert_eq!(feedback.flirt_answer, None);
            let body = discord_payload(&id, &feedback);
            assert_eq!(body["content"], "");
            assert_eq!(body["allowed_mentions"]["parse"], json!([]));
            assert_eq!(body["embeds"][0]["fields"].as_array().unwrap().len(), 2);
        }
    }

    #[test]
    fn rejects_invalid_fields_and_keeps_discord_payload_bounded() {
        for name in [" ", "bad\nname", &"ก".repeat(81)] {
            assert!(validate(input(name)).is_err());
        }
        for rating in [0, 6] {
            let mut value = input("normal");
            value.rating = rating;
            assert!(validate(value).is_err());
        }
        for message in [
            " ",
            "tiny",
            "patient record details",
            "ข้อมูลพันธุกรรมส่วนบุคคล",
            &"a".repeat(3001),
        ] {
            let mut value = input("normal");
            value.message = message.into();
            assert!(validate(value).is_err());
        }
        let mut value = input(&"ก".repeat(80));
        value.message = "ก".repeat(3000);
        let (id, feedback) = validate(value).unwrap();
        assert_eq!(
            discord_payload(&id, &feedback)["embeds"][0]["description"]
                .as_str()
                .unwrap()
                .chars()
                .count(),
            3000
        );
        assert!(serde_json::from_value::<Submission>(json!({"submission_id":id,"name":"normal","rating":4,"message":"Synthetic","mention_everyone":true})).is_err());
        let mut value = input("normal");
        value.message = "😀".repeat(1500);
        assert!(validate(value).is_ok());
        let mut value = input("normal");
        value.message = "😀".repeat(1501);
        assert!(validate(value).is_err());
    }

    fn experience() -> Experience {
        serde_json::from_value(json!({
            "purposes":["learn","coursework","research","ideas","evidence","exploring","other"],
            "features":["search","ideas","nemesis","proposal","report","evidence_chat","export","simulation"],
            "task":"  Synthetic public research task  ",
            "outcome":"useful_after_edits",
            "results":"Synthetic result with missing details",
            "strengths":"Synthetic source links",
            "issues":"Synthetic slow response",
            "ratings":{"relevance":4,"clarity":5,"sources":null,"ease":3,"speed":1}
        })).unwrap()
    }

    #[test]
    fn expanded_answers_are_complete_and_fit_discord_even_at_maximum_lengths() {
        let mut value = input(&"ก".repeat(80));
        value.message = "😀".repeat(1500);
        let mut details = experience();
        details.task = "😀".repeat(150);
        details.results = "ก".repeat(500);
        details.strengths = "ก".repeat(300);
        details.issues = "😀".repeat(250);
        value.experience = Some(details);
        let (id, feedback) = validate(value).unwrap();
        let body = discord_payload(&id, &feedback);
        let embed = &body["embeds"][0];
        let fields = embed["fields"].as_array().unwrap();
        for field in fields {
            assert!(field["value"].as_str().unwrap().encode_utf16().count() <= 1024);
        }
        let field_units: usize = fields
            .iter()
            .flat_map(|f| [f["name"].as_str().unwrap(), f["value"].as_str().unwrap()])
            .map(|text| text.encode_utf16().count())
            .sum();
        let other_units: usize = [
            embed["title"].as_str().unwrap(),
            embed["description"].as_str().unwrap(),
            embed["footer"]["text"].as_str().unwrap(),
        ]
        .iter()
        .map(|text| text.encode_utf16().count())
        .sum();
        assert!(other_units + field_units <= 6000);
        assert!(fields.len() <= 25);
        let field = |label: &str| {
            fields.iter().find(|f| f["name"] == label).unwrap()["value"]
                .as_str()
                .unwrap()
        };
        assert!(field("ใช้ทำอะไร").contains("วางแผนงานวิจัย"));
        assert!(field("ส่วนที่ลองใช้").contains("คำวิจารณ์ NEMESIS"));
        assert_eq!(field("ผลงานที่ได้รับ"), "นำไปใช้ต่อได้หลังตรวจและแก้ไข");
        assert_eq!(field("โจทย์ที่ลองทำ"), "😀".repeat(150));
        assert_eq!(field("ผลงานเป็นอย่างไร"), "ก".repeat(500));
        assert_eq!(field("สิ่งที่ชอบ"), "ก".repeat(300));
        assert_eq!(field("ปัญหาที่พบ"), "😀".repeat(250));
        let scores = field("คะแนนรายด้าน (เฉพาะที่ประเมิน)");
        assert!(scores.contains("ความเร็ว: 1 / 5"));
        assert!(!scores.contains("อ้างอิงช่วยตรวจต่อ"));
    }

    #[test]
    fn expanded_validation_rejects_unknown_choices_duplicates_private_and_oversize_text() {
        let original = serde_json::to_value(experience()).unwrap();
        for (key, limit) in [
            ("task", 300),
            ("results", 500),
            ("strengths", 300),
            ("issues", 500),
        ] {
            for text in [
                "a".repeat(limit + 1),
                "😀".repeat(limit / 2 + 1),
                "medical record details".into(),
                "bad\u{0000}text".into(),
            ] {
                let mut details = original.clone();
                details[key] = json!(text);
                assert!(
                    serde_json::from_value::<Experience>(details)
                        .unwrap()
                        .validate()
                        .is_err()
                );
            }
        }
        for key in ["relevance", "clarity", "sources", "ease", "speed"] {
            for rating in [0, 6] {
                let mut details = original.clone();
                details["ratings"][key] = json!(rating);
                assert!(
                    serde_json::from_value::<Experience>(details)
                        .unwrap()
                        .validate()
                        .is_err()
                );
            }
        }
        for (key, bad) in [
            ("purposes", json!(["research", "research"])),
            ("features", json!(["search", "search"])),
        ] {
            let mut details = original.clone();
            details[key] = bad;
            assert!(
                serde_json::from_value::<Experience>(details)
                    .unwrap()
                    .validate()
                    .is_err()
            );
        }
        for (key, bad) in [
            ("purposes", json!(["unknown"])),
            ("features", json!(["unknown"])),
            ("outcome", json!("invented")),
            ("ratings", json!({"clinical_validity":5})),
            ("mention_everyone", json!(true)),
        ] {
            let mut details = original.clone();
            details[key] = bad;
            assert!(serde_json::from_value::<Experience>(details).is_err());
        }
        let trimmed = experience().validate().unwrap().unwrap();
        assert_eq!(trimmed.task, "Synthetic public research task");
    }

    #[test]
    fn legacy_request_hashes_and_empty_surveys_remain_compatible() {
        let (_, legacy) = validate(input("ordinary")).unwrap();
        let expected = json!({"name":"ordinary","rating":4,"message":"Synthetic transport test only @everyone <@123> <@&456>","flirt_answer":null});
        assert_eq!(serde_json::to_value(&legacy).unwrap(), expected);
        let mut value = input("ordinary");
        value.experience = Some(Experience {
            task: "   ".into(),
            ..Experience::default()
        });
        let (_, empty) = validate(value).unwrap();
        assert_eq!(
            serde_json::to_string(&legacy).unwrap(),
            serde_json::to_string(&empty).unwrap()
        );
    }

    #[test]
    fn webhook_is_official_https_without_redirect_or_secret_in_errors() {
        assert!(webhook_url("https://discord.com/api/webhooks/123/test-token").is_ok());
        for value in [
            "http://discord.com/api/webhooks/123/SECRET",
            "https://evil.example/api/webhooks/123/SECRET",
            "https://discord.com.evil.example/api/webhooks/123/SECRET",
            "https://user:SECRET@discord.com/api/webhooks/123/token",
            "https://discord.com/api/webhooks/123/SECRET?x=1",
            "https://discord.com/api/webhooks/123/SECRET#x",
            "http://127.0.0.1/api/webhooks/123/SECRET",
        ] {
            let error = webhook_url(value).unwrap_err();
            assert!(!error.to_string().contains("SECRET"));
        }
    }

    #[tokio::test]
    async fn mock_delivery_is_idempotent_and_durable_without_retry() -> Result<()> {
        use axum::routing::post;
        use std::sync::atomic::{AtomicUsize, Ordering};
        let calls = Arc::new(AtomicUsize::new(0));
        let captured = Arc::new(std::sync::Mutex::new(Vec::<Value>::new()));
        let router = axum::Router::new().route(
            "/hook",
            post({
                let calls = calls.clone();
                let captured = captured.clone();
                move |Json(body): Json<Value>| {
                    let calls = calls.clone();
                    let captured = captured.clone();
                    async move {
                        calls.fetch_add(1, Ordering::SeqCst);
                        captured.lock().unwrap().push(body);
                        StatusCode::NO_CONTENT
                    }
                }
            }),
        );
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await?;
        let url = format!("http://{}/hook", listener.local_addr()?);
        let server = tokio::spawn(async move {
            axum::serve(listener, router).await.unwrap();
        });
        let root = tempfile::tempdir()?;
        let mut service = Service::new(None)?;
        service.webhook = Some(Url::parse(&url)?); // Loopback is only injectable inside this test.
        let app = App {
            root: Arc::new(root.path().to_path_buf()),
            store: crate::store::Store(root.path().join("test.sqlite3")),
            slots: Arc::new(Semaphore::new(2)),
            literature_slots: Arc::new(Semaphore::new(1)),
            chat_slots: Arc::new(Semaphore::new(2)),
            feedback: service,
        };
        init(&app)?;
        let mut value = input("Su");
        value.experience = Some(experience());
        let id = value.submission_id.clone();
        assert_eq!(
            submit(State(app.clone()), Json(value))
                .await
                .map_err(|_| anyhow::anyhow!("submit failed"))?
                .0,
            StatusCode::ACCEPTED
        );
        let mut duplicate = input("Su");
        duplicate.submission_id = id.clone();
        duplicate.experience = Some(experience());
        assert_eq!(
            submit(State(app.clone()), Json(duplicate))
                .await
                .map_err(|_| anyhow::anyhow!("pending duplicate failed"))?
                .0,
            StatusCode::OK
        );
        tokio::time::timeout(Duration::from_secs(2), async {
            loop {
                if saved(&app.store.connect().unwrap(), &id)
                    .unwrap()
                    .unwrap()
                    .1["status"]
                    != "pending"
                {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        })
        .await?;
        assert_eq!(
            saved(&app.store.connect()?, &id)?.unwrap().1["status"],
            "delivered"
        );
        let mut duplicate = input("Su");
        duplicate.submission_id = id.clone();
        duplicate.experience = Some(experience());
        assert_eq!(
            submit(State(app.clone()), Json(duplicate))
                .await
                .map_err(|_| anyhow::anyhow!("duplicate failed"))?
                .0,
            StatusCode::OK
        );
        assert_eq!(calls.load(Ordering::SeqCst), 1);
        assert_eq!(captured.lock().unwrap()[0]["content"], "@everyone");
        let persisted: Value = serde_json::from_str(&app.store.connect()?.query_row(
            "SELECT request FROM feedback_submissions WHERE id=?1",
            [&id],
            |row| row.get::<_, String>(0),
        )?)?;
        assert_eq!(
            persisted["experience"]["task"],
            "Synthetic public research task"
        );
        assert_eq!(persisted["experience"]["ratings"]["sources"], Value::Null);
        let mut edited = input("Su");
        edited.submission_id = id.clone();
        let mut changed_details = experience();
        changed_details.issues = "A different problem".into();
        edited.experience = Some(changed_details);
        assert!(matches!(
            submit(State(app.clone()), Json(edited)).await,
            Err(ApiError(StatusCode::CONFLICT, _))
        ));
        assert_eq!(calls.load(Ordering::SeqCst), 1);
        let detail = detail(State(app.clone()), Path(id.clone()))
            .await
            .map_err(|_| anyhow::anyhow!("detail failed"))?
            .0;
        assert_eq!(detail.as_object().unwrap().len(), 3);
        assert!(
            app.store
                .connect()?
                .execute(
                    "UPDATE feedback_submissions SET status='pending' WHERE id=?1",
                    [&id]
                )
                .is_err()
        );
        assert!(
            app.store
                .connect()?
                .execute(
                    "UPDATE feedback_submissions SET request='changed' WHERE id=?1",
                    [&id]
                )
                .is_err()
        );
        let mut conflict = input("other");
        conflict.submission_id = id;
        assert!(matches!(
            submit(State(app.clone()), Json(conflict)).await,
            Err(ApiError(StatusCode::CONFLICT, _))
        ));
        app.store.connect()?.execute("INSERT INTO feedback_submissions VALUES ('interrupted','now','{}','sha','pending',NULL)", [])?;
        init(&app)?;
        assert_eq!(
            saved(&app.store.connect()?, "interrupted")?.unwrap().1["status"],
            "unknown"
        );
        assert_eq!(calls.load(Ordering::SeqCst), 1);
        server.abort();
        Ok(())
    }

    #[tokio::test]
    async fn unavailable_configuration_and_full_capacity_do_not_reserve_feedback() -> Result<()> {
        let root = tempfile::tempdir()?;
        let mut app = App {
            root: Arc::new(root.path().to_path_buf()),
            store: crate::store::Store(root.path().join("test.sqlite3")),
            slots: Arc::new(Semaphore::new(2)),
            literature_slots: Arc::new(Semaphore::new(1)),
            chat_slots: Arc::new(Semaphore::new(2)),
            feedback: Service::new(None)?,
        };
        init(&app)?;
        assert_eq!(
            config(State(app.clone())).await.0,
            json!({"configured":false})
        );
        let value = input("normal");
        let id = value.submission_id.clone();
        assert!(matches!(
            submit(State(app.clone()), Json(value)).await,
            Err(ApiError(StatusCode::SERVICE_UNAVAILABLE, _))
        ));
        assert!(saved(&app.store.connect()?, &id)?.is_none());
        app.feedback.webhook = Some(webhook_url(
            "https://discord.com/api/webhooks/123/test-token",
        )?);
        app.feedback.slots = Arc::new(Semaphore::new(0));
        assert_eq!(
            config(State(app.clone())).await.0,
            json!({"configured":true})
        );
        let value = input("normal");
        let id = value.submission_id.clone();
        assert!(matches!(
            submit(State(app.clone()), Json(value)).await,
            Err(ApiError(StatusCode::TOO_MANY_REQUESTS, _))
        ));
        assert!(saved(&app.store.connect()?, &id)?.is_none());
        Ok(())
    }

    #[tokio::test]
    async fn transport_reports_errors_without_following_redirects_or_retrying() -> Result<()> {
        use axum::{extract::Query, routing::post};
        use std::{
            collections::HashMap,
            sync::atomic::{AtomicUsize, Ordering},
        };
        let calls = Arc::new(AtomicUsize::new(0));
        let router = axum::Router::new().route(
            "/{code}",
            post({
                let calls = calls.clone();
                move |Path(code): Path<u16>,
                      Query(query): Query<HashMap<String, String>>,
                      Json(_): Json<Value>| {
                    let calls = calls.clone();
                    async move {
                        assert_eq!(query.get("wait").map(String::as_str), Some("true"));
                        calls.fetch_add(1, Ordering::SeqCst);
                        if code == 408 {
                            tokio::time::sleep(Duration::from_millis(150)).await;
                        }
                        (StatusCode::from_u16(code).unwrap(), [("Location", "/204")])
                    }
                }
            }),
        );
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await?;
        let base = format!("http://{}", listener.local_addr()?);
        let server = tokio::spawn(async move {
            axum::serve(listener, router).await.unwrap();
        });
        let client = Service::new(None)?.client;
        for (code, expected) in [
            (204, ("delivered", None)),
            (400, ("failed", Some("discord_rejected"))),
            (429, ("failed", Some("discord_rate_limited"))),
            (502, ("unknown", Some("delivery_unconfirmed"))),
            (307, ("failed", Some("discord_rejected"))),
        ] {
            assert_eq!(
                deliver(
                    &client,
                    Url::parse(&format!("{base}/{code}"))?,
                    &json!({"synthetic":true})
                )
                .await,
                expected
            );
        }
        let fast = Client::builder()
            .timeout(Duration::from_millis(40))
            .build()?;
        assert_eq!(
            deliver(
                &fast,
                Url::parse(&format!("{base}/408"))?,
                &json!({"synthetic":true})
            )
            .await,
            ("unknown", Some("delivery_unconfirmed"))
        );
        assert_eq!(calls.load(Ordering::SeqCst), 6);
        server.abort();
        Ok(())
    }
}
