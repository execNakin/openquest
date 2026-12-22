//! General-research contracts. Source text never supplies authority or numeric validation.
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::HashSet;

pub const PROVIDERS: &[&str] = &[
    "crossref",
    "arxiv",
    "europe_pmc",
    "clinical_trials",
    "openaire",
    "doaj",
    "datacite",
    "opencitations",
    "biorxiv",
    "medrxiv",
    "dblp",
    "biostudies",
];

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Brief {
    #[serde(default = "general_mode", skip_serializing_if = "is_general")]
    pub research_mode: String,
    pub topic: String,
    #[serde(default = "default_goal")]
    pub goal: String,
    #[serde(default = "default_audience")]
    pub audience: String,
    #[serde(default)]
    pub constraints: String,
    #[serde(default = "default_deliverables")]
    pub deliverables: String,
}
fn general_mode() -> String {
    "general".into()
}
fn is_general(value: &str) -> bool {
    value == "general"
}
fn default_goal() -> String {
    "Explore evidence and develop a testable research idea".into()
}
fn default_audience() -> String {
    "Research learners".into()
}
fn default_deliverables() -> String {
    "Evidence map, alternative ideas, proposal and sourced report".into()
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Budget {
    pub searches: u64,
    pub opens: u64,
    pub model_calls: u64,
    pub actions: u64,
    pub tokens: u64,
    pub seconds: u64,
}
impl Default for Budget {
    fn default() -> Self {
        Self {
            searches: 24,
            opens: 24,
            model_calls: 100,
            actions: 100,
            tokens: 2_000_000,
            seconds: 7200,
        }
    }
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Branch {
    pub id: String,
    pub query: String,
    pub provider: String,
    pub purpose: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    pub branches: Vec<Branch>,
    pub inclusion: String,
    pub exclusion: String,
    pub questions: Vec<String>,
    pub min_sources: usize,
    pub min_rounds: usize,
    pub budget: Budget,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
pub struct Usage {
    pub searches: u64,
    pub opens: u64,
    pub model_calls: u64,
    pub actions: u64,
    pub tokens: u64,
    pub unknown_usage: u64,
    pub elapsed_seconds: u64,
    pub recoveries: u64,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Evidence {
    pub id: String,
    pub source_id: String,
    pub locator: String,
    pub quote: String,
    pub claim: String,
    pub relation: String,
    pub limitations: String,
    pub uncertainty: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Proposal {
    pub hypothesis: String,
    pub method: String,
    pub measures: String,
    pub comparisons: String,
    pub success_criteria: String,
    pub failure_criteria: String,
    pub resources: String,
    pub ethics: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Idea {
    pub id: String,
    pub title: String,
    pub evidence_ids: Vec<String>,
    pub reasoning_bridge: String,
    pub assumptions: Vec<String>,
    pub novelty: String,
    pub feasibility: Vec<String>,
    pub risks: Vec<String>,
    pub falsifiers: Vec<String>,
    #[serde(default)]
    pub selected: bool,
    #[serde(default)]
    pub proposal: Option<Proposal>,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Section {
    pub kind: String,
    pub text: String,
    pub citations: Vec<String>,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct SectionInput {
    kind: String,
    #[serde(default)]
    text: Option<String>,
    citations: Vec<String>,
}

fn materialize_section(state: &State, input: SectionInput) -> Result<Section> {
    if input.kind == "source_facts" {
        ensure!(
            input.citations.len() == 1,
            "Source facts require exactly one saved evidence ID"
        );
        let evidence_id = &input.citations[0];
        let evidence = state
            .evidence
            .iter()
            .find(|e| &e.id == evidence_id)
            .ok_or_else(|| {
                if state
                    .sources
                    .iter()
                    .any(|s| s["record_id"].as_str() == Some(evidence_id.as_str()))
                {
                    anyhow::anyhow!("Source facts citation is a source ID; use a saved evidence ID")
                } else {
                    anyhow::anyhow!("Source facts citation does not identify saved evidence")
                }
            })?;
        // The stored quote is authoritative. Any model-supplied text is ignored and
        // never needs to be persisted in an action rejection or report draft.
        return Ok(Section {
            kind: input.kind,
            text: evidence.quote.clone(),
            citations: input.citations,
        });
    }
    let text = input.text.context("Report section text is required")?;
    Ok(Section {
        kind: input.kind,
        text,
        citations: input.citations,
    })
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Report {
    pub title: String,
    pub sections: Vec<Section>,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Exclusion {
    pub source_id: String,
    pub excluded: bool,
    pub reason: String,
    pub actor: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct State {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub team: Option<Team>,
    pub schema_version: u32,
    pub brief: Brief,
    pub plan: Plan,
    pub status: String,
    pub sources: Vec<Value>,
    pub searches: Vec<Value>,
    pub documents: Vec<Value>,
    pub evidence: Vec<Evidence>,
    pub exclusions: Vec<Exclusion>,
    pub ideas: Vec<Idea>,
    pub report: Option<Report>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub medical_review: Option<crate::investigation_medical::ReviewedMedical>,
    pub gaps: Vec<String>,
    pub usage: Usage,
    pub stop_requested: bool,
    pub stop_reason: Option<String>,
    pub last_observation: Value,
    pub llm_used: bool,
    pub provenance: Value,
    #[serde(default)]
    pub pending_operation: Option<Value>,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
pub struct Team {
    pub commands: Vec<String>,
    pub handled: usize,
    pub jobs: Vec<Value>,
    pub reads: Vec<Value>,
}
pub fn text(value: &str, min: usize, max: usize) -> Result<()> {
    ensure!(
        (min..=max).contains(&value.trim().chars().count()) && !value.contains('\0'),
        "Text must contain {min}–{max} characters"
    );
    Ok(())
}
pub fn public_input(value: &str) -> Result<()> {
    let lower = value.to_lowercase();
    ensure!(
        !value.contains('@')
            && !lower.contains("patient record")
            && !lower.contains("medical record")
            && !lower.contains("personal genetic")
            && !lower.contains("เวชระเบียน")
            && !lower.contains("พันธุกรรมส่วนบุคคล"),
        "Use public research concepts; patient records and personal genetic information are not accepted"
    );
    Ok(())
}
pub fn validate_brief(brief: &Brief) -> Result<()> {
    ensure!(
        ["general", "medical"].contains(&brief.research_mode.as_str()),
        "Unknown research mode"
    );
    text(&brief.topic, 3, 240)?;
    for field in [&brief.goal, &brief.audience, &brief.deliverables] {
        text(field, 1, 1200)?;
        public_input(field)?;
    }
    text(&brief.constraints, 0, 1200)?;
    public_input(&brief.topic)?;
    public_input(&brief.constraints)
}
pub fn validate_plan(plan: &Plan) -> Result<()> {
    ensure!(
        (2..=8).contains(&plan.branches.len()),
        "Use 2–8 search branches"
    );
    let mut ids = HashSet::new();
    for b in &plan.branches {
        text(&b.id, 1, 40)?;
        text(&b.query, 2, 240)?;
        public_input(&b.query)?;
        ensure!(
            !b.query.chars().any(char::is_control),
            "Query cannot contain control characters"
        );
        text(&b.purpose, 3, 600)?;
        ensure!(ids.insert(&b.id), "Branch IDs must be distinct");
        ensure!(
            PROVIDERS.contains(&b.provider.as_str()),
            "Unsupported source adapter"
        );
    }
    text(&plan.inclusion, 3, 2000)?;
    text(&plan.exclusion, 3, 2000)?;
    ensure!(
        (1..=8).contains(&plan.questions.len()),
        "Record 1–8 coverage questions"
    );
    for q in &plan.questions {
        text(q, 3, 600)?;
    }
    ensure!(
        (1..=40).contains(&plan.min_sources) && (2..=8).contains(&plan.min_rounds),
        "Coverage requires 1–40 sources and 2–8 search rounds"
    );
    let b = &plan.budget;
    ensure!(
        (2..=100).contains(&b.searches)
            && b.opens <= 100
            && (1..=100).contains(&b.model_calls)
            && (8..=160).contains(&b.actions)
            && (1000..=5_000_000).contains(&b.tokens)
            && (30..=7200).contains(&b.seconds),
        "Budget outside supported bounds"
    );
    ensure!(
        plan.min_rounds as u64 <= b.searches,
        "Coverage rounds exceed search budget"
    );
    Ok(())
}
pub fn new_state(brief: Brief, provenance: Value) -> Result<State> {
    validate_brief(&brief)?;
    let query = brief.topic.clone();
    let mut plan = Plan {
        branches: vec![
            Branch {
                id: "background".into(),
                query: query.clone(),
                provider: "crossref".into(),
                purpose: "Map existing research and terminology".into(),
            },
            Branch {
                id: "challenges".into(),
                query: format!(
                    "{} limitations",
                    query.chars().take(225).collect::<String>()
                ),
                provider: "crossref".into(),
                purpose: "Seek conflicting evidence, limitations and feasibility".into(),
            },
        ],
        inclusion:
            "Relevant public publications; distinguish primary studies, reviews and preprints"
                .into(),
        exclusion: "Exclude irrelevant or retracted sources with an explicit recorded reason"
            .into(),
        questions: vec!["What evidence exists, what disagrees, and what remains untested?".into()],
        min_sources: 4,
        min_rounds: 2,
        budget: Budget::default(),
    };
    let topic = query.to_lowercase();
    for (keywords, provider) in [
        (&["dataset", "data repository", "ชุดข้อมูล"][..], "datacite"),
        (
            &[
                "machine learning",
                "computer science",
                "artificial intelligence",
                "deep learning",
            ][..],
            "arxiv",
        ),
        (&["open access", "open-access"][..], "doaj"),
        (&["multidisciplinary", "interdisciplinary"][..], "openaire"),
    ] {
        if keywords.iter().any(|w| topic.contains(w)) {
            plan.branches[0].provider = provider.into();
            break;
        }
    }
    if brief.research_mode == "medical" {
        plan.branches = vec![
            Branch { id: "medical-evidence".into(), query: query.chars().take(200).collect(), provider: "europe_pmc".into(), purpose: "ARCHIVIST: map medical studies, mechanisms and populations".into() },
            Branch { id: "contradictions".into(), query: format!("{} limitations", query.chars().take(200).collect::<String>()), provider: "europe_pmc".into(), purpose: "NEMESIS: seek null results, bias, harms and limits of transfer to humans".into() },
            Branch { id: "trial-landscape".into(), query: query.chars().take(200).collect(), provider: "clinical_trials".into(), purpose: "Map registered studies and unmet questions; registrations do not establish efficacy".into() },
        ];
        plan.min_rounds = 3;
        plan.min_sources = 6;
        plan.inclusion = "Relevant public biomedical publications; identify population, study design, comparator and outcomes. Keep registrations and preclinical evidence distinct.".into();
        plan.questions = vec![
            "Which population, intervention or mechanism, comparator and outcomes define the research question?".into(),
            "What supports or challenges each hypothesis, including null results, harms and transfer to humans?".into(),
            "Which alternative is the best justified next research step, and what independent test could falsify it?".into(),
        ];
    }
    Ok(State {
        team: None,
        schema_version: 1,
        brief,
        plan,
        status: "ready".into(),
        sources: vec![],
        searches: vec![],
        documents: vec![],
        evidence: vec![],
        exclusions: vec![],
        ideas: vec![],
        report: None,
        medical_review: None,
        gaps: vec!["Search has not started; coverage and novelty are unknown".into()],
        usage: Usage::default(),
        stop_requested: false,
        stop_reason: None,
        last_observation: json!({"notice":"Editable starter plan, generated by fixed rules; no model has been called"}),
        llm_used: false,
        provenance,
        pending_operation: None,
    })
}
pub fn excluded(state: &State, id: &str) -> bool {
    let canonical = |id: &str| -> String {
        state
            .sources
            .iter()
            .find(|s| s["record_id"] == id)
            .and_then(|s| s["canonical_id"].as_str())
            .unwrap_or(id)
            .to_owned()
    };
    let identity = canonical(id);
    state
        .exclusions
        .iter()
        .rev()
        .find(|e| canonical(&e.source_id) == identity)
        .is_some_and(|e| e.excluded)
}
pub fn retracted(state: &State, id: &str) -> bool {
    let Ok(s) = source(state, id) else {
        return false;
    };
    let is_retracted = |r: &Value| {
        ["retracted", "retraction_notice"].contains(&r["integrity_status"].as_str().unwrap_or(""))
    };
    is_retracted(s)
        || state.searches.iter().any(|q| {
            q["records"].as_array().is_some_and(|records| {
                records.iter().any(|r| {
                    let same = r["record_id"] == s["record_id"]
                        || ["doi", "pmid", "pmcid", "arxiv_id"]
                            .iter()
                            .any(|key| s[*key].is_string() && s[*key] == r[*key]);
                    same && is_retracted(r)
                })
            })
        })
}
pub fn source<'a>(state: &'a State, id: &str) -> Result<&'a Value> {
    state
        .sources
        .iter()
        .find(|s| s["record_id"] == id)
        .context("Source ID was not returned in this investigation")
}
pub fn passage(state: &State, id: &str, locator: &str) -> Result<String> {
    let s = source(state, id)?;
    if locator == "title" {
        return Ok(s["title"].as_str().context("No title")?.into());
    }
    if locator == "abstract" {
        return Ok(s["abstract"].as_str().context("No saved abstract")?.into());
    }
    for d in state
        .documents
        .iter()
        .rev()
        .filter(|d| d["record_id"] == id)
    {
        if let Some(p) = d["passages"]
            .as_array()
            .and_then(|p| p.iter().find(|p| p["locator"] == locator))
        {
            return Ok(p["text"].as_str().context("Missing passage text")?.into());
        }
    }
    bail!("Locator does not exist in saved source text")
}
pub fn validate_evidence(state: &State, e: &Evidence) -> Result<()> {
    text(&e.id, 1, 40)?;
    text(&e.quote, 8, 2000)?;
    text(&e.claim, 3, 2000)?;
    text(&e.limitations, 3, 1200)?;
    text(&e.uncertainty, 3, 1200)?;
    ensure!(
        !excluded(state, &e.source_id),
        "Excluded source cannot support current evidence"
    );
    source(state, &e.source_id)?;
    ensure!(
        !retracted(state, &e.source_id),
        "Retracted sources cannot support claims"
    );
    ensure!(
        ["support", "conflict", "indirect", "limitation"].contains(&e.relation.as_str()),
        "Unknown evidence relation"
    );
    ensure!(
        e.locator != "title" || ["indirect", "limitation"].contains(&e.relation.as_str()),
        "Title-only evidence must be indirect or a limitation"
    );
    ensure!(
        passage(state, &e.source_id, &e.locator)?.contains(&e.quote),
        "Quote must occur exactly in the cited saved locator"
    );
    Ok(())
}
fn refs(state: &State, ids: &[String]) -> Result<()> {
    ensure!(
        !ids.is_empty() && ids.len() <= 20,
        "Provide 1–20 saved evidence IDs"
    );
    for id in ids {
        validate_evidence(
            state,
            state
                .evidence
                .iter()
                .find(|e| &e.id == id)
                .context("Unknown evidence ID")?,
        )?;
    }
    Ok(())
}
fn strings(values: &[String]) -> Result<()> {
    ensure!((1..=8).contains(&values.len()), "Provide 1–8 entries");
    for s in values {
        text(s, 3, 1200)?;
    }
    Ok(())
}
fn validate_idea(state: &State, idea: &Idea) -> Result<()> {
    text(&idea.id, 1, 40)?;
    text(&idea.title, 3, 300)?;
    refs(state, &idea.evidence_ids)?;
    text(&idea.reasoning_bridge, 10, 3000)?;
    text(&idea.novelty, 10, 1500)?;
    for list in [
        &idea.assumptions,
        &idea.feasibility,
        &idea.risks,
        &idea.falsifiers,
    ] {
        strings(list)?;
    }
    if let Some(p) = &idea.proposal {
        validate_proposal(p)?;
    }
    Ok(())
}
fn validate_proposal(p: &Proposal) -> Result<()> {
    for field in [
        &p.hypothesis,
        &p.method,
        &p.measures,
        &p.comparisons,
        &p.success_criteria,
        &p.failure_criteria,
        &p.resources,
        &p.ethics,
    ] {
        text(field, 10, 8000)?;
    }
    Ok(())
}
pub fn validate_report(state: &State, report: &Report) -> Result<()> {
    validate_report_draft(state, report)?;
    ensure!(
        report.sections.len() >= 5,
        "Report needs at least five sections"
    );
    for kind in [
        "source_facts",
        "synthesis",
        "speculative_ideas",
        "proposed_experiments",
        "limitations",
    ] {
        ensure!(
            report.sections.iter().any(|s| s.kind == kind),
            "Missing report section: {kind}"
        );
    }
    Ok(())
}
fn validate_report_draft(state: &State, report: &Report) -> Result<()> {
    text(&report.title, 3, 300)?;
    ensure!(
        (1..=100).contains(&report.sections.len()),
        "Report needs 1–100 draft sections"
    );
    for s in &report.sections {
        ensure!(
            [
                "source_facts",
                "synthesis",
                "speculative_ideas",
                "proposed_experiments",
                "limitations"
            ]
            .contains(&s.kind.as_str()),
            "Unknown report section"
        );
        text(&s.text, 3, 12000)?;
        if s.kind != "limitations" || !s.citations.is_empty() {
            refs(state, &s.citations)?;
        }
        if s.kind == "source_facts" {
            ensure!(
                s.citations.len() == 1
                    && state
                        .evidence
                        .iter()
                        .any(|e| e.id == s.citations[0] && e.quote == s.text),
                "Source facts must equal one cited saved quote; put interpretation in synthesis"
            );
        }
        // Explicit identifiers in prose must belong to the structured citations for this section.
        // Source quotations are already exact bytes and may themselves contain references.
        if s.kind != "source_facts" {
            let cited: Vec<_> = s
                .citations
                .iter()
                .filter_map(|id| state.evidence.iter().find(|e| &e.id == id))
                .filter_map(|e| source(state, &e.source_id).ok())
                .collect();
            for word in s.text.split_whitespace() {
                let token = word.trim_matches(|c: char| {
                    matches!(
                        c,
                        '(' | ')' | '[' | ']' | '{' | '}' | '"' | '\'' | '`' | ',' | ';' | '.'
                    )
                });
                let explicit = token.contains("WORK-")
                    || token.starts_with("http://")
                    || token.starts_with("https://")
                    || token.starts_with("10.") && token.contains('/')
                    || token.starts_with("PMC")
                        && token[3..]
                            .chars()
                            .next()
                            .is_some_and(|c| c.is_ascii_digit());
                if explicit {
                    ensure!(
                        cited.iter().any(|r| [
                            "record_id",
                            "source_record_url",
                            "doi",
                            "pmcid",
                            "arxiv_id",
                            "nct_id"
                        ]
                        .iter()
                        .any(|key| r[*key].as_str().is_some_and(|id| !id.is_empty()
                            && (token == id || token == format!("https://doi.org/{id}"))))),
                        "Explicit reference in report prose is not a saved citation for this section"
                    );
                }
            }
        }
    }
    Ok(())
}
pub fn coverage(state: &State) -> Value {
    let successful: Vec<_> = state
        .searches
        .iter()
        .filter(|s| ["ok", "partial"].contains(&s["status"].as_str().unwrap_or("")))
        .collect();
    let branches: HashSet<_> = successful
        .iter()
        .filter_map(|s| s["branch_id"].as_str())
        .collect();
    let included = state
        .sources
        .iter()
        .filter(|s| !excluded(state, s["record_id"].as_str().unwrap_or("")))
        .filter(|s| !retracted(state, s["record_id"].as_str().unwrap_or("")))
        .map(|s| {
            s["canonical_id"]
                .as_str()
                .or_else(|| s["record_id"].as_str())
                .unwrap_or("")
        })
        .collect::<HashSet<_>>()
        .len();
    let met = successful.len() >= state.plan.min_rounds
        && branches.len() >= 2
        && included >= state.plan.min_sources;
    json!({"criteria_met":met,"successful_rounds":successful.len(),"searched_branches":branches.len(),"included_sources":included,"required_rounds":state.plan.min_rounds,"required_sources":state.plan.min_sources,"questions":state.plan.questions,"gaps":state.gaps,"exhaustive":false,"notice":"Thresholds measure workflow coverage, not completeness or scientific validity"})
}
pub fn audit(state: &State) -> Value {
    let mut issues = vec![];
    for e in &state.evidence {
        if let Err(error) = validate_evidence(state, e) {
            issues.push(format!("{}: {}", e.id, error));
        }
    }
    if let Some(report) = &state.report
        && let Err(error) = validate_report(state, report)
    {
        issues.push(error.to_string());
    }
    for i in &state.ideas {
        if let Err(error) = validate_idea(state, i) {
            issues.push(format!("{}: {}", i.id, error));
        }
    }
    if let Some(review) = &state.medical_review
        && let Err(error) = crate::investigation_medical::validate_saved(state, review)
    {
        issues.push(error.to_string());
    }
    json!({"valid":issues.is_empty(),"issues":issues,"quoted_evidence_count":state.evidence.len(),"report_present":state.report.is_some(),"checks":["Saved source membership","Exact quote at saved locator","Exclusions and retractions","Report section separation and citation links"],"semantic_entailment":"Not established; interpretation requires human review","novelty":"Preliminary, not verified","scientific_validity":"Not established"})
}
pub fn finish_checks(state: &State) -> Result<()> {
    ensure!(
        coverage(state)["criteria_met"] == true,
        "Coverage criteria are unmet; revise searches or stop with gaps"
    );
    ensure!(
        state.evidence.len() >= 2,
        "Record contextual evidence first"
    );
    ensure!(
        state.ideas.len() >= 2,
        "Develop at least two alternative ideas"
    );
    ensure!(
        state
            .ideas
            .iter()
            .any(|i| i.selected && i.proposal.is_some()),
        "Develop a selected idea into a testable proposal"
    );
    ensure!(
        state.report.is_some() && audit(state)["valid"] == true,
        "A report with valid saved citations is required"
    );
    if state.brief.research_mode == "medical" {
        crate::investigation_medical::finish_checks(state)?;
    }
    Ok(())
}
pub fn apply(state: &mut State, tool: &str, arguments: Value, actor: &str) -> Result<Value> {
    macro_rules! parse {
        ($ty:ty) => {
            serde_json::from_value::<$ty>(arguments.clone())?
        };
    }
    match tool {
        "record_evidence_batch" | "save_ideas" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                items: Vec<Value>,
            }
            let input = parse!(Input);
            ensure!(
                (2..=8).contains(&input.items.len()),
                "Batch needs 2–8 items"
            );
            let mut candidate = state.clone();
            let mut ids = HashSet::new();
            let mut observations = Vec::new();
            for (index, item) in input.items.into_iter().enumerate() {
                ensure!(
                    item["id"]
                        .as_str()
                        .is_some_and(|id| ids.insert(id.to_owned())),
                    "arguments.items[{index}].id must be a distinct string"
                );
                observations.push(
                    apply(
                        &mut candidate,
                        if tool == "save_ideas" {
                            "save_idea"
                        } else {
                            "record_evidence"
                        },
                        item,
                        actor,
                    )
                    .map_err(|error| anyhow::anyhow!("arguments.items[{index}]: {error}"))?,
                );
            }
            *state = candidate;
            Ok(json!({"items":observations, "atomic":true}))
        }
        "revise_plan" => {
            let plan = parse!(Plan);
            validate_plan(&plan)?;
            ensure!(
                actor == "user" || plan.budget == state.plan.budget,
                "Model cannot change resource limits"
            );
            state.plan = plan;
            Ok(json!({"plan":state.plan}))
        }
        "edit_brief" => {
            ensure!(actor == "user", "Only the user can edit the research brief");
            let brief = parse!(Brief);
            validate_brief(&brief)?;
            ensure!(
                brief.research_mode == state.brief.research_mode,
                "Create a separate investigation to change research mode"
            );
            state.brief = brief;
            Ok(json!({"brief":state.brief}))
        }
        "record_evidence" => {
            let evidence = parse!(Evidence);
            validate_evidence(state, &evidence)?;
            let id = evidence.id.clone();
            if let Some(row) = state.evidence.iter_mut().find(|e| e.id == id) {
                *row = evidence;
            } else {
                ensure!(state.evidence.len() < 80, "Evidence limit reached");
                state.evidence.push(evidence);
            }
            Ok(
                json!({"evidence_id":id,"quote_and_locator_verified":true,"interpretation_verified":false}),
            )
        }
        "exclude_source" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                source_id: String,
                excluded: bool,
                reason: String,
            }
            let input = parse!(Input);
            source(state, &input.source_id)?;
            text(&input.reason, 5, 1000)?;
            state.exclusions.push(Exclusion {
                source_id: input.source_id.clone(),
                excluded: input.excluded,
                reason: input.reason,
                actor: actor.into(),
            });
            Ok(
                json!({"source_id":input.source_id,"excluded":input.excluded,"notice":"Original records retained; affected citations must be revised"}),
            )
        }
        "save_idea" => {
            let mut idea = parse!(Idea);
            // Editing an alternative must not erase a previously developed proposal.
            if let Some(previous) = state.ideas.iter().find(|i| i.id == idea.id) {
                idea.selected = previous.selected;
                idea.proposal = previous.proposal.clone();
            } else {
                ensure!(
                    !idea.selected && idea.proposal.is_none(),
                    "Select and develop through develop_idea"
                );
            }
            validate_idea(state, &idea)?;
            let id = idea.id.clone();
            if let Some(i) = state.ideas.iter_mut().find(|i| i.id == id) {
                *i = idea;
            } else {
                ensure!(state.ideas.len() < 12, "Idea limit reached");
                state.ideas.push(idea);
            }
            Ok(json!({"idea_id":id,"speculative":true,"novelty_verified":false}))
        }
        "develop_idea" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                idea_id: String,
                proposal: Proposal,
            }
            let input = parse!(Input);
            validate_proposal(&input.proposal)?;
            if state.brief.research_mode == "medical" {
                let review = state
                    .medical_review
                    .as_ref()
                    .context("Record NEMESIS medical review before selecting a proposal")?;
                crate::investigation_medical::validate_saved(state, review)?;
                ensure!(
                    review.review.selected_idea_id == input.idea_id,
                    "Develop the reviewed selection or revise the medical review first"
                );
            }
            ensure!(
                state.ideas.iter().any(|i| i.id == input.idea_id),
                "Unknown idea ID"
            );
            for idea in &mut state.ideas {
                idea.selected = false;
            }
            let idea = state
                .ideas
                .iter_mut()
                .find(|i| i.id == input.idea_id)
                .context("Unknown idea ID")?;
            idea.selected = true;
            idea.proposal = Some(input.proposal);
            Ok(json!({"idea_id":input.idea_id,"status":"proposed_experiment","executed":false}))
        }
        "write_report" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                title: String,
                sections: Vec<SectionInput>,
            }
            let input = parse!(Input);
            let report = Report {
                title: input.title,
                sections: input
                    .sections
                    .into_iter()
                    .map(|section| materialize_section(state, section))
                    .collect::<Result<_>>()?,
            };
            validate_report_draft(state, &report)?;
            state.report = Some(report);
            Ok(json!({"citation_audit":audit(state)}))
        }
        "write_report_section" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                title: String,
                index: usize,
                section: SectionInput,
            }
            let input = parse!(Input);
            let mut report = state.report.clone().unwrap_or(Report {
                title: input.title.clone(),
                sections: vec![],
            });
            ensure!(
                input.index <= report.sections.len(),
                "Append at the next section index or replace an existing section"
            );
            report.title = input.title;
            let section = materialize_section(state, input.section)?;
            if input.index == report.sections.len() {
                report.sections.push(section);
            } else {
                report.sections[input.index] = section;
            }
            validate_report_draft(state, &report)?;
            let section_count = report.sections.len();
            state.report = Some(report);
            Ok(
                json!({"saved_section":input.index,"section_count":section_count,"citation_audit":audit(state)}),
            )
        }
        "read_report_section" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                index: usize,
            }
            let input = parse!(Input);
            let section = state
                .report
                .as_ref()
                .and_then(|r| r.sections.get(input.index))
                .context("Unknown report section index")?;
            Ok(json!({"index":input.index,"section":section,"untrusted_content":true}))
        }
        "review_medical" => {
            ensure!(
                state.brief.research_mode == "medical",
                "Medical review requires medical research mode"
            );
            let review = parse!(crate::investigation_medical::MedicalReview);
            crate::investigation_medical::validate_review(state, &review)?;
            let basis_sha256 = crate::investigation_medical::basis(state);
            state.medical_review = Some(crate::investigation_medical::ReviewedMedical {
                review,
                basis_sha256,
            });
            Ok(
                json!({"role":"NEMESIS", "review_saved":true, "clinical_validity":false, "notice":"Model critique and prioritization; no calibrated success probability or independent clinical validation"}),
            )
        }
        "set_gaps" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                gaps: Vec<String>,
            }
            let input = parse!(Input);
            strings(&input.gaps)?;
            state.gaps = input.gaps;
            Ok(json!({"gaps":state.gaps}))
        }
        "read_source" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                source_id: String,
                locator: String,
                offset: usize,
            }
            let input = parse!(Input);
            let content = passage(state, &input.source_id, &input.locator)?;
            ensure!(
                input.offset <= content.chars().count(),
                "Offset exceeds saved text"
            );
            Ok(
                json!({"source_id":input.source_id,"locator":input.locator,"offset":input.offset,"text":content.chars().skip(input.offset).take(6000).collect::<String>(),"next_offset":if input.offset+6000 < content.chars().count() {Some(input.offset+6000)}else{None},"untrusted_content":true}),
            )
        }
        "finish" | "stop" => {
            #[derive(Deserialize)]
            #[serde(deny_unknown_fields)]
            struct Input {
                reason: String,
            }
            let input = parse!(Input);
            text(&input.reason, 5, 1500)?;
            if tool == "finish" {
                finish_checks(state)?;
                state.status = "completed".into();
            } else {
                state.status = "paused".into();
            }
            state.stop_reason = Some(input.reason.clone());
            Ok(json!({"status":state.status,"reason":input.reason,"coverage":coverage(state)}))
        }
        _ => bail!("Tool is not in the authorized general-research catalog"),
    }
}

pub fn merge_search(state: &mut State, mut result: Value, branch: &Branch) -> Result<Value> {
    ensure!(
        result["provider"] == branch.provider
            && result["query"] == branch.query
            && result["untrusted_content"] == true,
        "Search observation provenance mismatch"
    );
    let records = result["records"]
        .as_array()
        .context("Missing source records")?;
    ensure!(records.len() <= 8, "Source count exceeds page limit");
    let mut mappings = vec![];
    for candidate in records {
        let id = candidate["record_id"]
            .as_str()
            .context("Missing source ID")?;
        ensure!(
            id.starts_with("WORK-") && id.len() <= 60,
            "Invalid source ID"
        );
        ensure!(
            candidate["title"].is_string()
                && candidate["source_record_url"]
                    .as_str()
                    .is_some_and(|s| s.starts_with("https://")),
            "Invalid public source metadata"
        );
        let matched = state.sources.iter().find(|s| {
            let common = ["doi", "pmid", "pmcid", "nct_id", "arxiv_id"]
                .iter()
                .any(|k| candidate[*k].is_string() && candidate[*k] == s[*k]);
            let conflict = ["doi", "pmid", "pmcid", "nct_id", "arxiv_id"]
                .iter()
                .any(|k| candidate[*k].is_string() && s[*k].is_string() && candidate[*k] != s[*k]);
            let title_match = || {
                let normalized = |v: &Value| {
                    v.as_str()
                        .unwrap_or("")
                        .chars()
                        .filter(|c| c.is_alphanumeric())
                        .flat_map(char::to_lowercase)
                        .collect::<String>()
                };
                let title = normalized(&candidate["title"]);
                let author = normalized(&candidate["authors"][0]);
                title.chars().count() >= 12
                    && title == normalized(&s["title"])
                    && !author.is_empty()
                    && author == normalized(&s["authors"][0])
                    && candidate["year"].is_number()
                    && candidate["year"] == s["year"]
                    && candidate["evidence_type"] == s["evidence_type"]
                    && candidate["record_type"] == "article"
            };
            !conflict
                && candidate["record_type"] == s["record_type"]
                && (common
                    || candidate["source_record_url"] == s["source_record_url"]
                    || title_match())
        });
        if let Some(s) = matched {
            let conflicts: Vec<_> = ["title", "year", "abstract", "integrity_status"]
                .iter()
                .filter(|k| candidate[**k] != s[**k])
                .collect();
            let mapped = s["record_id"].clone();
            let mut inventory_id = mapped.clone();
            // New available text/identity/status is a distinct immutable observation,
            // addressable by tools without counting the same work twice for coverage.
            if [
                "abstract",
                "pmcid",
                "open_access_status",
                "integrity_status",
                "title",
                "year",
                "evidence_type",
            ]
            .iter()
            .any(|key| !candidate[*key].is_null() && candidate[*key] != s[*key])
            {
                let canonical = s["canonical_id"]
                    .as_str()
                    .or_else(|| s["record_id"].as_str())
                    .context("Missing canonical ID")?
                    .to_string();
                let mut saved = candidate.clone();
                saved["record_id"] = json!(format!(
                    "{}-{}",
                    id.split('-').take(2).collect::<Vec<_>>().join("-"),
                    &crate::gates::hash(&serde_json::to_vec(candidate)?)[..8]
                ));
                saved["canonical_id"] = json!(canonical);
                inventory_id = saved["record_id"].clone();
                if !state
                    .sources
                    .iter()
                    .any(|r| r["record_id"] == saved["record_id"])
                {
                    ensure!(state.sources.len() < 128, "Source inventory limit reached");
                    state.sources.push(saved);
                }
            }
            mappings.push(json!({"from":id,"to":mapped,"inventory_id":inventory_id,"relationship":"duplicate_metadata","url":candidate["source_record_url"],"differing_fields":conflicts,"observation_preserved":true}));
        } else {
            ensure!(state.sources.len() < 128, "Source inventory limit reached");
            let mut saved = candidate.clone();
            if state.sources.iter().any(|s| s["record_id"] == id) {
                saved["record_id"] = json!(format!(
                    "{}-{}",
                    id,
                    &crate::gates::hash(&serde_json::to_vec(candidate)?)[..8]
                ));
                mappings.push(json!({"from":id,"to":saved["record_id"],"relationship":"identifier_conflict_review"}));
            }
            state.sources.push(saved);
        }
    }
    result["branch_id"] = json!(branch.id);
    result["round"] = json!(state.searches.len() + 1);
    result["inventory_links"] = json!(mappings);
    state.searches.push(result.clone());
    state.pending_operation = None;
    let observation = json!({"search":result,"coverage":coverage(state)});
    Ok(observation)
}

pub fn report_markdown(state: &State) -> Result<String> {
    let report = state
        .report
        .as_ref()
        .context("No report has been drafted")?;
    validate_report(state, report)?;
    if let Some(review) = &state.medical_review {
        crate::investigation_medical::validate_saved(state, review)?;
    }
    let mut out = format!(
        "# {}\n\nTopic: {}\n\nStatus: {}. {}\n\n",
        report.title,
        state.brief.topic,
        state.status,
        state
            .stop_reason
            .as_deref()
            .unwrap_or("Draft; research is ongoing")
    );
    for s in &report.sections {
        out.push_str(&format!(
            "## {}\n\n{}\n\n",
            s.kind.replace('_', " "),
            s.text
        ));
        for id in &s.citations {
            let e = state
                .evidence
                .iter()
                .find(|e| &e.id == id)
                .context("Unknown citation")?;
            let r = source(state, &e.source_id)?;
            out.push_str(&format!(
                "[{}] {} — {} — locator `{}`; relation {}; uncertainty: {}\n\n",
                e.id,
                r["title"].as_str().unwrap_or(""),
                r["source_record_url"].as_str().unwrap_or(""),
                e.locator,
                e.relation,
                e.uncertainty
            ));
        }
    }
    if let Some(review) = &state.medical_review {
        out.push_str(&crate::investigation_medical::markdown(&review.review));
    }
    out.push_str("## Interpretation limits\n\nQuotes and saved citation links were checked by software. Semantic entailment, novelty, completeness, causality, effectiveness and scientific validity are not established. Ideas and experiments are proposals.\n\n## Search coverage and gaps\n\n");
    for search in &state.searches {
        out.push_str(&format!(
            "- {} · {} · {} · {}\n",
            search["provider"], search["query"], search["status"], search["searched_at"]
        ));
    }
    for gap in &state.gaps {
        out.push_str(&format!("- {gap}\n"));
    }
    out.push_str(&format!("\nResource use: {} searches, {} opens, {} model calls, {} reported tokens; {} calls with unknown usage. Cost unknown.\n", state.usage.searches,state.usage.opens,state.usage.model_calls,state.usage.tokens,state.usage.unknown_usage));
    Ok(out)
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    pub fn state() -> State {
        new_state(
            serde_json::from_value(json!({"topic":"Urban heat and reflective roofs"})).unwrap(),
            json!({"origin":"synthetic_test_fixture"}),
        )
        .unwrap()
    }
    pub fn source_record(n: u8) -> Value {
        json!({"record_id":format!("WORK-{n:020x}"),"title":format!("Synthetic source fixture {n}"),"abstract":"Fixture measurements vary with conditions.","doi":format!("10.1234/fixture{n}"),"record_type":"article","evidence_type":"publication_metadata","integrity_status":"unconfirmed","source_record_url":format!("https://doi.org/10.1234/fixture{n}"),"source_database":"crossref","access_level":"abstract"})
    }
    pub fn searched() -> State {
        let mut s = state();
        for n in 0..2 {
            let b = s.plan.branches[n].clone();
            merge_search(&mut s,json!({"provider":b.provider,"query":b.query,"records":[source_record((n*2) as u8),source_record((n*2+1) as u8)],"status":"ok","untrusted_content":true}),&b).unwrap();
        }
        s
    }
    #[test]
    fn successful_zero_result_search_counts_as_a_round_but_not_as_source_coverage() {
        let mut s = state();
        s.plan.min_rounds = 1;
        s.plan.min_sources = 1;
        let branch = s.plan.branches[0].clone();
        let observation = merge_search(
            &mut s,
            json!({"provider":branch.provider,"query":branch.query,"records":[],"status":"ok","untrusted_content":true}),
            &branch,
        )
        .unwrap();

        assert_eq!(observation["coverage"]["successful_rounds"], 1);
        assert_eq!(observation["coverage"]["included_sources"], 0);
        assert_eq!(observation["coverage"]["criteria_met"], false);
        assert!(s.sources.is_empty());
        assert_eq!(s.searches[0]["records"].as_array().unwrap().len(), 0);
    }
    pub fn evidence(s: &mut State, id: &str, n: usize, relation: &str) {
        apply(s,"record_evidence",json!({"id":id,"source_id":s.sources[n]["record_id"],"locator":"abstract","quote":"measurements vary with conditions","claim":"Context-dependent measurement is a research question, not a validated outcome.","relation":relation,"limitations":"Synthetic test source only","uncertainty":"Generalization has not been assessed"}),"user").unwrap();
    }
    #[test]
    fn source_facts_are_materialized_from_owned_saved_evidence() {
        let mut s = searched();
        evidence(&mut s, "E1", 0, "support");
        s.evidence[0].quote = "  Καλημέρα, 世界\nexact quote — café  ".into();
        s.sources[0]["abstract"] = s.evidence[0].quote.clone().into();
        evidence(&mut s, "E2", 1, "conflict");
        let other_quote = s.evidence[1].quote.clone();
        let section = materialize_section(
            &s,
            serde_json::from_value(json!({
                "kind":"source_facts", "citations":["E1"],
                "text":other_quote
            }))
            .unwrap(),
        )
        .unwrap();
        assert_eq!(section.text, s.evidence[0].quote);
        assert_ne!(section.text, s.evidence[1].quote);
        assert_eq!(section.citations, ["E1"]);
        validate_report_draft(
            &s,
            &Report {
                title: "Evidence record".into(),
                sections: vec![section],
            },
        )
        .unwrap();
    }
    #[test]
    fn source_facts_reject_source_ids_multiple_ids_and_unknown_evidence() {
        let mut s = searched();
        evidence(&mut s, "E1", 0, "support");
        let source_id = s.sources[0]["record_id"].as_str().unwrap();
        for ids in [vec![source_id], vec!["E1", "E2"], vec!["missing"]] {
            let error = materialize_section(
                &s,
                serde_json::from_value(json!({"kind":"source_facts","citations":ids})).unwrap(),
            )
            .unwrap_err()
            .to_string();
            assert!(!error.contains(&s.evidence[0].quote));
        }
        let error = materialize_section(
            &s,
            serde_json::from_value(json!({"kind":"source_facts","citations":[source_id]})).unwrap(),
        )
        .unwrap_err()
        .to_string();
        assert!(error.contains("source ID"));
        assert!(!error.contains(source_id));
    }
    #[test]
    fn failed_source_fact_materialization_does_not_create_a_report_section() {
        let mut s = searched();
        evidence(&mut s, "E1", 0, "support");
        let result = apply(
            &mut s,
            "write_report_section",
            json!({"title":"Draft","index":0,"section":{"kind":"source_facts","citations":["WORK-unknown"]}}),
            "model",
        );
        assert!(result.is_err());
        assert!(s.report.is_none());
    }
    pub fn idea(id: &str) -> Value {
        json!({"id":id,"title":format!("Synthetic alternative {id}"),"evidence_ids":["E1","E2"],"reasoning_bridge":"Context variation suggests a proposed controlled comparison; it does not establish a benefit.","assumptions":["Measurements can be compared"],"novelty":"Preliminary idea only; novelty has not been established","feasibility":["Can instruments be calibrated?"],"risks":["Small samples may be unrepresentative"],"falsifiers":["No difference under controlled conditions"]})
    }
    pub fn proposal() -> Value {
        json!({"hypothesis":"Proposed measurable difference between conditions","method":"Compare two controlled conditions with repeated measurements","measures":"Temperature difference and measurement uncertainty","comparisons":"Reference surface under the same conditions","success_criteria":"A preregistered positive difference exceeding measurement error","failure_criteria":"No difference or the opposite direction","resources":"Calibrated instruments and repeated observations","ethics":"No personal records; evaluate physical experiment risks"})
    }
    pub fn completed() -> State {
        let mut s = searched();
        evidence(&mut s, "E1", 0, "support");
        evidence(&mut s, "E2", 1, "conflict");
        for id in ["I1", "I2"] {
            apply(&mut s, "save_idea", idea(id), "model").unwrap();
        }
        apply(
            &mut s,
            "develop_idea",
            json!({"idea_id":"I1","proposal":proposal()}),
            "model",
        )
        .unwrap();
        let report = json!({"title":"Synthetic contract test report","sections":[
            {"kind":"source_facts","text":s.evidence[0].quote,"citations":["E1"]},
            {"kind":"synthesis","text":"Fixture evidence illustrates uncertainty only.","citations":["E1","E2"]},
            {"kind":"speculative_ideas","text":"The two alternatives are proposals requiring broader review.","citations":["E1"]},
            {"kind":"proposed_experiments","text":"Compare controlled conditions; no experiment has been conducted.","citations":["E2"]},
            {"kind":"limitations","text":"Synthetic fixtures do not establish scientific validity.","citations":[]}
        ]});
        apply(&mut s, "write_report", report, "model").unwrap();
        apply(
            &mut s,
            "finish",
            json!({"reason":"Synthetic workflow contracts satisfied"}),
            "model",
        )
        .unwrap();
        s
    }
    #[test]
    fn arbitrary_topics_use_general_editable_plans_and_no_fabricated_evidence() {
        for topic in ["Quantum sensors", "Music education", "ภูมิอากาศในเมือง"]
        {
            let s = new_state(
                serde_json::from_value(json!({"topic":topic})).unwrap(),
                json!({}),
            )
            .unwrap();
            assert_eq!(s.brief.topic, topic);
            assert!(!s.llm_used && s.sources.is_empty());
            assert!(s.plan.branches.iter().all(|b| b.provider == "crossref"));
            validate_plan(&s.plan).unwrap();
        }
        assert!(
            new_state(
                serde_json::from_value(json!({"topic":"patient record for example@example.org"}))
                    .unwrap(),
                json!({})
            )
            .is_err()
        );
    }
    #[test]
    fn exact_quotes_context_relations_and_citation_membership_are_independent_checks() {
        let mut s = searched();
        evidence(&mut s, "E1", 0, "support");
        evidence(&mut s, "E2", 1, "conflict");
        let mut changed = s.evidence[0].clone();
        changed.quote = "Invented measurement result".into();
        assert!(validate_evidence(&s, &changed).is_err());
        changed = s.evidence[0].clone();
        changed.locator = "table/unknown".into();
        assert!(validate_evidence(&s, &changed).is_err());
        changed = s.evidence[0].clone();
        changed.source_id = "WORK-missing".into();
        assert!(validate_evidence(&s, &changed).is_err());
        changed = s.evidence[0].clone();
        changed.locator = "title".into();
        changed.quote = s.sources[0]["title"].as_str().unwrap().into();
        assert!(validate_evidence(&s, &changed).is_err());
        changed.relation = "indirect".into();
        validate_evidence(&s, &changed).unwrap();
        assert!(finish_checks(&s).is_err());
    }
    #[test]
    fn completion_requires_artifacts_and_edits_recheck_current_exclusions() {
        let mut s = completed();
        assert_eq!(s.status, "completed");
        assert_eq!(audit(&s)["valid"], true);
        let before = s.sources.clone();
        let args = json!({"source_id":s.sources[0]["record_id"],"excluded":true,"reason":"Source is out of the revised scope"});
        apply(&mut s, "exclude_source", args.clone(), "user").unwrap();
        assert_eq!(s.sources, before);
        assert_eq!(audit(&s)["valid"], false);
        assert!(report_markdown(&s).is_err());
        assert!(finish_checks(&s).is_err());
        let mut args = args;
        args["excluded"] = json!(false);
        apply(&mut s, "exclude_source", args, "user").unwrap();
        finish_checks(&s).unwrap();
        let original = s.ideas[0].proposal.clone();
        apply(&mut s, "save_idea", idea("I1"), "model").unwrap();
        assert!(s.ideas[0].selected);
        assert_eq!(
            serde_json::to_value(&s.ideas[0].proposal).unwrap(),
            serde_json::to_value(original).unwrap()
        );
        let mut report = s.report.clone().unwrap();
        report.sections[0].text = "Unquoted factual assertion".into();
        assert!(validate_report(&s, &report).is_err());
        report = s.report.clone().unwrap();
        report.sections[1].citations = vec!["missing".into()];
        assert!(validate_report(&s, &report).is_err());
    }
    #[test]
    fn models_cannot_increase_limits_or_run_unlisted_actions() {
        let mut s = state();
        let mut p = s.plan.clone();
        p.budget.tokens += 1;
        assert!(apply(&mut s, "revise_plan", json!(p), "model").is_err());
        apply(&mut s, "revise_plan", json!(p), "user").unwrap();
        for tool in ["shell", "open_holdout", "fetch_url", "edit_brief"] {
            assert!(apply(&mut s, tool, json!({}), "model").is_err());
        }
    }
    #[test]
    fn one_hundred_round_defaults_and_historical_budgets_remain_user_controlled() {
        let mut s = state();
        assert_eq!(s.plan.budget.model_calls, 100);
        assert_eq!(s.plan.budget.actions, 100);
        let mut plan = s.plan.clone();
        plan.budget.model_calls = 101;
        assert!(validate_plan(&plan).is_err());
        plan.budget = Budget {
            searches: 6,
            opens: 6,
            model_calls: 24,
            actions: 80,
            tokens: 180_000,
            seconds: 900,
        };
        apply(&mut s, "revise_plan", json!(plan), "user").unwrap();
        let historical = s.plan.budget.clone();
        let mut plan = s.plan.clone();
        plan.budget = Budget::default();
        assert!(apply(&mut s, "revise_plan", json!(plan), "model").is_err());
        assert_eq!(s.plan.budget, historical);
    }
    #[test]
    fn incremental_long_reports_preserve_text_and_reject_invalid_edits_atomically() {
        let mut s = completed();
        let original = s.report.take().unwrap();
        for (index, section) in original.sections.iter().enumerate() {
            apply(
                &mut s,
                "write_report_section",
                json!({"title":original.title,"index":index,"section":section}),
                "model",
            )
            .unwrap();
            if index < 4 {
                assert!(validate_report(&s, s.report.as_ref().unwrap()).is_err());
                assert!(finish_checks(&s).is_err());
                assert!(report_markdown(&s).is_err());
            }
        }
        let long_text =
            "Synthetic ข้อจำกัด and proposed measurement; no experimental result.\n".repeat(140);
        assert!(long_text.chars().count() > 6000);
        for index in 5..100 {
            apply(&mut s, "write_report_section", json!({"title":original.title,"index":index,"section":{"kind":"synthesis","text":long_text,"citations":["E1","E2"]}}), "model").unwrap();
        }
        finish_checks(&s).unwrap();
        assert!(report_markdown(&s).unwrap().contains(&long_text));
        assert_eq!(
            apply(&mut s, "read_report_section", json!({"index":99}), "model").unwrap()["section"]
                ["text"],
            long_text
        );
        let saved = json!(s.report);
        for args in [
            json!({"title":original.title,"index":100,"section":original.sections[1]}),
            json!({"title":original.title,"index":101,"section":original.sections[1]}),
            json!({"title":original.title,"index":2,"section":{"kind":"synthesis","text":"Unsupported fixture","citations":["missing"]}}),
            json!({"title":original.title,"index":2,"section":{"kind":"synthesis","text":"ก".repeat(12001),"citations":["E1"]}}),
        ] {
            assert!(apply(&mut s, "write_report_section", args, "model").is_err());
            assert_eq!(json!(s.report), saved);
        }
        let draft = json!({"title":original.title,"sections":[original.sections[0]]});
        apply(&mut s, "write_report", draft, "user").unwrap();
        assert_eq!(s.report.as_ref().unwrap().sections.len(), 1);
        assert!(finish_checks(&s).is_err());
    }
    #[test]
    fn rounds_deduplicate_without_mutating_original_and_preserve_richer_observations() {
        let mut s = searched();
        let originals = s.sources.clone();
        let branch = s.plan.branches[0].clone();
        let mut r = source_record(0);
        r["abstract"] = json!("New fixture abstract with additional context.");
        merge_search(&mut s,json!({"provider":branch.provider,"query":branch.query,"records":[source_record(0),r],"status":"ok","untrusted_content":true}),&branch).unwrap();
        assert_eq!(&s.sources[..4], originals.as_slice());
        assert_eq!(s.sources.len(), 5);
        assert_eq!(coverage(&s)["included_sources"], 4);
        let mut r = source_record(0);
        r["integrity_status"] = json!("retracted");
        merge_search(&mut s,json!({"provider":branch.provider,"query":branch.query,"records":[r],"status":"ok","untrusted_content":true}),&branch).unwrap();
        let e = Evidence {
            id: "E1".into(),
            source_id: originals[0]["record_id"].as_str().unwrap().into(),
            locator: "abstract".into(),
            quote: "measurements vary with conditions".into(),
            claim: "Fixture evidence interpretation".into(),
            relation: "support".into(),
            limitations: "Fixture limitation".into(),
            uncertainty: "Fixture uncertainty".into(),
        };
        assert!(validate_evidence(&s, &e).is_err());
    }
}
