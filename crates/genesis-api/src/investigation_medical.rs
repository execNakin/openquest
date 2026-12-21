//! Biomedical appraisal and adversarial selection, separate from clinical/statistical validation.
use crate::{
    gates,
    investigation_model::{self as model, State},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::HashSet;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Appraisal {
    pub evidence_id: String,
    pub study_type: String,
    pub population: String,
    pub intervention: String,
    pub comparator: String,
    pub outcomes: String,
    pub limitations: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Comparison {
    pub idea_id: String,
    pub evidence_ids: Vec<String>,
    pub potential_benefit: String,
    pub risks: String,
    pub feasibility: String,
    pub uncertainty: String,
    pub rationale: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Challenge {
    pub concern: String,
    pub evidence_ids: Vec<String>,
    pub required_check: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MedicalReview {
    pub research_question: String,
    pub appraisals: Vec<Appraisal>,
    pub comparisons: Vec<Comparison>,
    pub selected_idea_id: String,
    pub selection_reason: String,
    pub critical_challenges: Vec<Challenge>,
    pub next_validation: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct ReviewedMedical {
    pub review: MedicalReview,
    pub basis_sha256: String,
}
pub fn basis(state: &State) -> String {
    let ideas: Vec<Value> = state
        .ideas
        .iter()
        .map(|i| {
            let mut value = json!(i);
            value.as_object_mut().unwrap().remove("selected");
            value.as_object_mut().unwrap().remove("proposal");
            value
        })
        .collect();
    gates::hash(&serde_json::to_vec(&json!({"brief":state.brief,"plan":state.plan,"sources":state.sources,"evidence":state.evidence,"exclusions":state.exclusions,"ideas":ideas})).unwrap())
}
fn references(state: &State, ids: &[String]) -> Result<()> {
    ensure!(
        !ids.is_empty() && ids.len() <= 20,
        "Medical review needs saved evidence references"
    );
    for id in ids {
        model::validate_evidence(
            state,
            state
                .evidence
                .iter()
                .find(|e| &e.id == id)
                .context("Unknown medical evidence reference")?,
        )?;
    }
    Ok(())
}
pub fn validate_review(state: &State, review: &MedicalReview) -> Result<()> {
    for text in [
        &review.research_question,
        &review.selection_reason,
        &review.next_validation,
    ] {
        model::text(text, 15, 3000)?;
    }
    ensure!(
        state.ideas.len() >= 2 && review.comparisons.len() == state.ideas.len(),
        "Compare every alternative, with at least two ideas"
    );
    let mut compared = HashSet::new();
    for c in &review.comparisons {
        ensure!(
            compared.insert(&c.idea_id) && state.ideas.iter().any(|i| i.id == c.idea_id),
            "Medical comparisons need distinct saved idea IDs"
        );
        references(state, &c.evidence_ids)?;
        for field in [
            &c.potential_benefit,
            &c.risks,
            &c.feasibility,
            &c.uncertainty,
            &c.rationale,
        ] {
            model::text(field, 10, 2000)?;
        }
    }
    ensure!(
        compared.contains(&review.selected_idea_id),
        "Selection must be a compared saved idea"
    );
    ensure!(
        review.appraisals.len() == state.evidence.len(),
        "Appraise every saved evidence entry"
    );
    let mut appraised = HashSet::new();
    let mut works = HashSet::new();
    for a in &review.appraisals {
        ensure!(
            appraised.insert(&a.evidence_id),
            "Duplicate medical evidence appraisal"
        );
        references(state, std::slice::from_ref(&a.evidence_id))?;
        let e = state
            .evidence
            .iter()
            .find(|e| e.id == a.evidence_id)
            .unwrap();
        ensure!(
            e.locator != "title",
            "Medical appraisal requires saved abstract or paragraph evidence"
        );
        let source = model::source(state, &e.source_id)?;
        works.insert(source["canonical_id"].as_str().unwrap_or(&e.source_id));
        ensure!(
            [
                "systematic_review",
                "randomized_trial",
                "observational",
                "preclinical",
                "registry",
                "unassessed"
            ]
            .contains(&a.study_type.as_str()),
            "Unknown medical study type"
        );
        if source["source_database"] == "clinical_trials" {
            ensure!(
                a.study_type == "registry",
                "Trial registration must remain registry evidence"
            );
        }
        for field in [
            &a.population,
            &a.intervention,
            &a.comparator,
            &a.outcomes,
            &a.limitations,
        ] {
            model::text(field, 3, 2000)?;
        }
    }
    ensure!(
        works.len() >= 3,
        "Medical review needs evidence from at least three distinct works"
    );
    ensure!(
        state
            .evidence
            .iter()
            .any(|e| ["conflict", "limitation"].contains(&e.relation.as_str())),
        "Record conflicting evidence or an explicit evidence limitation"
    );
    ensure!(
        (2..=8).contains(&review.critical_challenges.len()),
        "NEMESIS must record 2–8 critical challenges"
    );
    for c in &review.critical_challenges {
        references(state, &c.evidence_ids)?;
        model::text(&c.concern, 10, 2000)?;
        model::text(&c.required_check, 10, 2000)?;
    }
    Ok(())
}
pub fn validate_saved(state: &State, saved: &ReviewedMedical) -> Result<()> {
    ensure!(
        saved.basis_sha256 == basis(state),
        "Medical review is stale after evidence, plan or idea edits; review again"
    );
    validate_review(state, &saved.review)
}
pub fn finish_checks(state: &State) -> Result<()> {
    let saved = state
        .medical_review
        .as_ref()
        .context("NEMESIS medical review is required")?;
    validate_saved(state, saved)?;
    ensure!(
        state.ideas.iter().filter(|i| i.selected).count() == 1
            && state.ideas.iter().any(|i| i.selected
                && i.id == saved.review.selected_idea_id
                && i.proposal.is_some()),
        "Develop exactly the reviewed selected idea"
    );
    ensure!(
        !state
            .gaps
            .iter()
            .any(|g| g.starts_with("Search has not started")),
        "Update remaining evidence gaps before medical completion"
    );
    let cited: HashSet<_> = state
        .report
        .as_ref()
        .context("Medical report required")?
        .sections
        .iter()
        .flat_map(|s| &s.citations)
        .collect();
    let mut works = HashSet::new();
    for e in state.evidence.iter().filter(|e| cited.contains(&e.id)) {
        let source = model::source(state, &e.source_id)?;
        works.insert(source["canonical_id"].as_str().unwrap_or(&e.source_id));
    }
    ensure!(
        works.len() >= 3,
        "Medical report must cite evidence from at least three distinct works"
    );
    Ok(())
}
pub fn markdown(review: &MedicalReview) -> String {
    let mut out = format!(
        "## Medical research decision and NEMESIS review\n\n{}\n\nSelected research hypothesis: {}\n\n{}\n\nThis is the best justified next research step among the reviewed alternatives, not a calibrated probability of success or a treatment recommendation. Study classifications and critique are model interpretations, not formal GRADE or independent clinical validation.\n\n",
        review.research_question, review.selected_idea_id, review.selection_reason
    );
    for a in &review.appraisals {
        out.push_str(&format!("### Evidence appraisal [{}]\n\nType: {}. Population: {}. Intervention: {}. Comparator: {}. Outcomes: {}. Limitations: {}\n\n", a.evidence_id, a.study_type, a.population, a.intervention, a.comparator, a.outcomes, a.limitations));
    }
    for c in &review.comparisons {
        out.push_str(&format!("### Alternative {}\n\nEvidence: {}. Potential benefit: {}. Risks: {}. Feasibility: {}. Uncertainty: {}. Selection tradeoff: {}\n\n", c.idea_id, c.evidence_ids.join(", "), c.potential_benefit, c.risks, c.feasibility, c.uncertainty, c.rationale));
    }
    for c in &review.critical_challenges {
        out.push_str(&format!(
            "- NEMESIS [{}]: {} Required check: {}\n",
            c.evidence_ids.join(", "),
            c.concern,
            c.required_check
        ));
    }
    out.push_str(&format!(
        "\nNext independent validation: {}\n\n",
        review.next_validation
    ));
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::investigation_model::{apply, tests as fixture};

    pub fn researched() -> State {
        let mut state = model::new_state(
            serde_json::from_value(
                json!({"topic":"Asthma airway epithelial research","research_mode":"medical"}),
            )
            .unwrap(),
            json!({"origin":"synthetic_test_fixture"}),
        )
        .unwrap();
        for n in 0..3 {
            let branch = state.plan.branches[n].clone();
            model::merge_search(&mut state,json!({"provider":branch.provider,"query":branch.query,"records":[fixture::source_record((n*2) as u8),fixture::source_record((n*2+1) as u8)],"status":"ok","untrusted_content":true}),&branch).unwrap();
        }
        for (n, relation) in ["support", "support", "limitation"].iter().enumerate() {
            fixture::evidence(&mut state, &format!("E{}", n + 1), n, relation);
        }
        apply(
            &mut state,
            "save_ideas",
            json!({"items":[fixture::idea("I1"),fixture::idea("I2")]}),
            "model",
        )
        .unwrap();
        state
    }
    pub fn review(state: &State) -> MedicalReview {
        serde_json::from_value(json!({
            "research_question":"Synthetic contract fixture for comparing biomedical research hypotheses",
            "appraisals":state.evidence.iter().map(|e|json!({"evidence_id":e.id,"study_type":"unassessed","population":"Unknown in synthetic fixture","intervention":"Not reported","comparator":"Not reported","outcomes":"Synthetic fixture only","limitations":"No scientific conclusion from fixtures"})).collect::<Vec<_>>(),
            "comparisons":state.ideas.iter().map(|i|json!({"idea_id":i.id,"evidence_ids":["E1","E2","E3"],"potential_benefit":"Proposed measurement only","risks":"No known scientific validity","feasibility":"Needs an independent data audit","uncertainty":"Synthetic records only","rationale":"A testable research step, not a clinical effect"})).collect::<Vec<_>>(),
            "selected_idea_id":"I1","selection_reason":"Synthetic contract selection only; no biomedical finding",
            "critical_challenges":[{"concern":"Synthetic fixtures cannot support efficacy","evidence_ids":["E3"],"required_check":"Retrieve genuine evidence before inference"},{"concern":"No independent observations are available","evidence_ids":["E1"],"required_check":"Freeze a protocol and validate independently"}],
            "next_validation":"Independent evidence and a frozen test are required; no experiment has run"
        })).unwrap()
    }
    #[test]
    fn medical_completion_requires_critique_selection_three_works_and_current_gaps() {
        let mut state = researched();
        assert_eq!(model::coverage(&state)["criteria_met"], true);
        let proposal = json!({"idea_id":"I1","proposal":fixture::proposal()});
        assert!(apply(&mut state, "develop_idea", proposal.clone(), "model").is_err());
        let review = review(&state);
        apply(&mut state, "review_medical", json!(review), "model").unwrap();
        assert!(
            apply(
                &mut state,
                "develop_idea",
                json!({"idea_id":"I2","proposal":fixture::proposal()}),
                "model"
            )
            .is_err()
        );
        apply(&mut state, "develop_idea", proposal, "model").unwrap();
        assert_eq!(state.ideas.iter().filter(|i| i.selected).count(), 1);
        let mut report = fixture::completed().report.unwrap();
        assert!(model::finish_checks(&state).is_err());
        apply(&mut state, "write_report", json!(report), "model").unwrap();
        apply(
            &mut state,
            "set_gaps",
            json!({"gaps":["Synthetic evidence is not a medical result"]}),
            "model",
        )
        .unwrap();
        assert!(model::finish_checks(&state).is_err());
        report.sections[1].citations.push("E3".into());
        apply(&mut state, "write_report", json!(report), "model").unwrap();
        model::finish_checks(&state).unwrap();
        assert!(model::report_markdown(&state).unwrap().contains("NEMESIS"));
        state.evidence[0].claim.push_str(" Revised interpretation.");
        assert!(model::finish_checks(&state).is_err());
        assert!(model::report_markdown(&state).is_err());
        assert_eq!(model::audit(&state)["valid"], false);
    }
    #[test]
    fn review_rejects_missing_alternatives_fake_references_duplicates_and_registry_misclassification()
     {
        let mut state = researched();
        let valid = review(&state);
        validate_review(&state, &valid).unwrap();
        let mut bad = valid.clone();
        bad.comparisons.pop();
        assert!(validate_review(&state, &bad).is_err());
        bad = valid.clone();
        bad.appraisals[0].evidence_id = "invented".into();
        assert!(validate_review(&state, &bad).is_err());
        bad = valid.clone();
        bad.appraisals[1] = bad.appraisals[0].clone();
        assert!(validate_review(&state, &bad).is_err());
        bad = valid.clone();
        bad.selected_idea_id = "invented".into();
        assert!(validate_review(&state, &bad).is_err());
        bad = valid.clone();
        bad.critical_challenges[0].evidence_ids = vec!["missing".into()];
        assert!(validate_review(&state, &bad).is_err());
        state.sources[0]["source_database"] = json!("clinical_trials");
        assert!(validate_review(&state, &valid).is_err());
        bad = valid.clone();
        bad.appraisals[0].study_type = "registry".into();
        validate_review(&state, &bad).unwrap();
        state.sources[1]["canonical_id"] = state.sources[0]["record_id"].clone();
        assert!(validate_review(&state, &bad).is_err());
    }
    #[test]
    fn batches_are_atomic_and_review_remains_valid_only_for_its_basis() {
        let mut state = researched();
        let original = json!(state);
        let mut bad = fixture::idea("I4");
        bad["evidence_ids"] = json!(["missing"]);
        assert!(
            apply(
                &mut state,
                "save_ideas",
                json!({"items":[fixture::idea("I3"),bad]}),
                "model"
            )
            .unwrap_err()
            .to_string()
            .contains("arguments.items[1]")
        );
        assert_eq!(json!(state), original);
        let valid = review(&state);
        apply(&mut state, "review_medical", json!(valid), "model").unwrap();
        let mut revised = state.medical_review.clone().unwrap().review;
        apply(
            &mut state,
            "develop_idea",
            json!({"idea_id":"I1","proposal":fixture::proposal()}),
            "model",
        )
        .unwrap();
        validate_saved(&state, state.medical_review.as_ref().unwrap()).unwrap();
        revised.selected_idea_id = "I2".into();
        apply(&mut state, "review_medical", json!(revised), "user").unwrap();
        assert_eq!(
            crate::investigation_tools::context(&state)["workflow_guidance"]["next_artifact_action"],
            "develop_idea"
        );
        apply(
            &mut state,
            "develop_idea",
            json!({"idea_id":"I2","proposal":fixture::proposal()}),
            "user",
        )
        .unwrap();
        assert!(!state.ideas[0].selected && state.ideas[0].proposal.is_some());
        state.plan.questions.push("Additional check".into());
        assert!(validate_saved(&state, state.medical_review.as_ref().unwrap()).is_err());
    }
}
