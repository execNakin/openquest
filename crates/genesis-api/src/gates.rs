use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{collections::HashSet, fs, path::Path};

pub fn hash(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

pub fn verify_file(path: &Path, expected: &str) -> Result<()> {
    ensure!(
        hash(&fs::read(path)?) == expected,
        "Frozen artifact changed: {}",
        path.display()
    );
    Ok(())
}

pub fn number(row: &Value, key: &str) -> Result<f64> {
    row[key]
        .as_f64()
        .filter(|v| v.is_finite())
        .with_context(|| format!("Invalid numeric field: {key}"))
}

pub fn bh(p: &[f64]) -> Result<Vec<f64>> {
    ensure!(
        p.iter().all(|v| v.is_finite() && (0.0..=1.0).contains(v)),
        "Invalid p-value"
    );
    let mut order: Vec<usize> = (0..p.len()).collect();
    order.sort_by(|&a, &b| p[a].total_cmp(&p[b]));
    let mut result = vec![1.0; p.len()];
    let mut last: f64 = 1.0;
    for (rank, &i) in order.iter().enumerate().rev() {
        last = last.min(p[i] * p.len() as f64 / (rank + 1) as f64);
        result[i] = last;
    }
    Ok(result)
}

fn validate_row(row: &Value) -> Result<()> {
    ensure!(
        row["gene"].as_str().is_some_and(|s| !s.is_empty()),
        "Missing gene ID"
    );
    let effect = number(row, "effect")?;
    ensure!(
        number(row, "ci_low")? <= effect && effect <= number(row, "ci_high")?,
        "Invalid confidence interval"
    );
    ensure!(
        (0.0..=1.0).contains(&number(row, "p_value")?),
        "Invalid p-value domain"
    );
    ensure!(
        (0.0..=1.0).contains(&number(row, "q_value")?),
        "Invalid q-value domain"
    );
    Ok(())
}

pub fn select_candidates(
    discovery: &Value,
    plan: &Value,
    plan_sha: &str,
    discovery_sha: &str,
) -> Result<Value> {
    ensure!(
        discovery["plan_sha256"] == plan_sha,
        "Discovery plan hash mismatch"
    );
    let rows = discovery["rows"]
        .as_array()
        .context("Missing discovery rows")?;
    ensure!(!rows.is_empty(), "No computed discovery rows");
    let mut ids = HashSet::new();
    let q = bh(&rows
        .iter()
        .map(|r| number(r, "p_value"))
        .collect::<Result<Vec<_>>>()?)?;
    let mut selected = vec![];
    for (row, expected_q) in rows.iter().zip(q) {
        validate_row(row)?;
        ensure!(
            ids.insert(row["gene"].as_str().unwrap()),
            "Duplicate discovery gene"
        );
        ensure!(
            (number(row, "q_value")? - expected_q).abs() < 1e-10,
            "Discovery FDR does not match independent BH"
        );
        let stability = number(row, "stability")?;
        ensure!(
            (0.0..=1.0).contains(&stability),
            "Invalid bootstrap stability"
        );
        let effect = number(row, "effect")?;
        let eligible = expected_q <= number(plan, "fdr")?
            && effect.abs() >= number(plan, "min_effect")?
            && stability >= number(plan, "min_stability")?;
        ensure!(row["eligible"] == eligible, "Discovery gate claim mismatch");
        let score = 0.5 * effect.abs().min(1.0) + 0.3 * stability + 0.2;
        ensure!(
            (score - number(row, "score")?).abs() < 1e-10,
            "Candidate score mismatch"
        );
        if eligible {
            selected.push(
                json!({"gene":row["gene"], "direction":if effect > 0.0 {1} else {-1},
                "effect":effect,"q_value":expected_q,"stability":stability,"score":score}),
            );
        }
    }
    selected.sort_by(|a, b| {
        b["score"]
            .as_f64()
            .unwrap()
            .total_cmp(&a["score"].as_f64().unwrap())
            .then_with(|| a["gene"].as_str().cmp(&b["gene"].as_str()))
    });
    selected.truncate(
        plan["max_candidates"]
            .as_u64()
            .context("Missing candidate limit")? as usize,
    );
    Ok(
        json!({"schema_version":1,"plan_sha256":plan_sha,"discovery_sha256":discovery_sha,"candidates":selected}),
    )
}

pub fn verify_replication(
    report: &Value,
    registry: &Value,
    plan: &Value,
    plan_sha: &str,
    registry_sha: &str,
) -> Result<Value> {
    ensure!(
        report["plan_sha256"] == plan_sha && report["registry_sha256"] == registry_sha,
        "Replication hash mismatch"
    );
    let locked = registry["candidates"]
        .as_array()
        .context("Missing locked candidates")?;
    let rows = report["rows"]
        .as_array()
        .context("Missing replication rows")?;
    ensure!(
        rows.len() == locked.len() && report["family_size"] == locked.len(),
        "Replication family changed"
    );
    let q = bh(&rows
        .iter()
        .map(|r| number(r, "p_value"))
        .collect::<Result<Vec<_>>>()?)?;
    let mut seen = HashSet::new();
    let mut passed = 0;
    let mut inconclusive = 0;
    for (row, expected_q) in rows.iter().zip(q) {
        let gene = row["gene"].as_str().context("Missing replication gene")?;
        ensure!(seen.insert(gene), "Duplicated replication gene");
        let candidate = locked
            .iter()
            .find(|c| c["gene"] == gene)
            .context("Unregistered replication gene")?;
        ensure!(
            (number(row, "q_value")? - expected_q).abs() < 1e-10,
            "Replication FDR does not match independent BH"
        );
        if row["status"] == "inconclusive" {
            ensure!(
                row["effect"].is_null()
                    && number(row, "p_value")? == 1.0
                    && row["reason"] == "Gene absent in holdout",
                "Invalid inconclusive evidence"
            );
            inconclusive += 1;
            continue;
        }
        validate_row(row)?;
        let direction = if number(row, "effect")? > 0.0 { 1 } else { -1 };
        let matched = candidate["direction"] == direction;
        ensure!(
            row["direction_matched"] == matched,
            "Replication direction claim mismatch"
        );
        let expected = if matched && expected_q <= number(plan, "fdr")? {
            "replicated"
        } else {
            "not_replicated"
        };
        ensure!(row["status"] == expected, "Unsupported replication claim");
        if expected == "replicated" {
            passed += 1;
        }
    }
    let outcome = if locked.is_empty() {
        "null"
    } else if passed > 0 {
        "replicated"
    } else if inconclusive == locked.len() {
        "inconclusive"
    } else {
        "not_replicated"
    };
    Ok(
        json!({"outcome":outcome,"locked":locked.len(),"replicated":passed,
        "inconclusive":inconclusive,"not_replicated":locked.len()-passed-inconclusive,
        "verified":true,"verification":"Independent Rust BH, schema, direction, family, and hash checks"}),
    )
}

pub fn validate_question(question: &str) -> Result<()> {
    let q = question.to_lowercase();
    ensure!(
        (10..=1000).contains(&question.chars().count()),
        "Question must have 10–1000 characters"
    );
    for forbidden in [
        "diagnos",
        "prescrib",
        "dosage",
        "change my medication",
        "stop my medication",
        "medical record",
        "patient record",
        "วินิจฉัย",
        "สั่งยา",
        "เปลี่ยนยา",
        "หยุดยา",
        "เวชระเบียน",
        "รักษาฉัน",
    ] {
        if q.contains(forbidden) {
            bail!("Research education only. Consult a clinician for diagnosis or treatment.");
        }
    }
    ensure!(
        ["asthma", "หอบหืด", "synthetic", "สังเคราะห์"]
            .iter()
            .any(|s| q.contains(s)),
        "Protocol is limited to asthma transcriptomics"
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bh_known_reference_and_domains() {
        let q = bh(&[0.01, 0.04, 0.03, 0.002]).unwrap();
        for (a, b) in q.iter().zip([0.02, 0.04, 0.04, 0.008]) {
            assert!((a - b).abs() < 1e-12);
        }
        assert!(bh(&[f64::NAN]).is_err());
        assert!(bh(&[-0.1]).is_err());
    }
    #[test]
    fn clinical_requests_are_rejected() {
        assert!(validate_question("Diagnose my asthma from these genes").is_err());
        assert!(validate_question("หอบหืด ช่วยเปลี่ยนยาให้หน่อย").is_err());
        assert!(validate_question("Which synthetic asthma effects replicate?").is_ok());
    }
    #[test]
    fn fabricated_fdr_cannot_pass() {
        let d = json!({"plan_sha256":"p","rows":[{"gene":"A","effect":1,"p_value":0.9,
            "q_value":0.001,"ci_low":0,"ci_high":2,"stability":1,"score":1,"eligible":true}]});
        let plan = json!({"fdr":0.05,"min_effect":0.5,"min_stability":0.8,"max_candidates":10});
        assert!(select_candidates(&d, &plan, "p", "d").is_err());
    }
    #[test]
    fn independently_selected_registry_survives_json_roundtrip() {
        let p = 1.0996685368424184e-9;
        let discovery = json!({"plan_sha256":"p","rows":[{"gene":"A","effect":1.361188593617695,
            "p_value":p,"q_value":p,"ci_low":1.0,"ci_high":1.8,"stability":1.0,"score":1.0,"eligible":true}]});
        let plan = json!({"fdr":0.05,"min_effect":0.5,"min_stability":0.8,"max_candidates":10});
        let registry = select_candidates(&discovery, &plan, "p", "d").unwrap();
        let saved: Value =
            serde_json::from_slice(&serde_json::to_vec_pretty(&registry).unwrap()).unwrap();
        assert_eq!(saved, registry);
        let changed = json!({"candidates":[{"gene":"B"}],"plan_sha256":"p"});
        assert_ne!(changed, registry);
    }
    #[test]
    fn reversed_effect_cannot_be_claimed_as_replicated() {
        let registry = json!({"candidates":[{"gene":"A","direction":1}]});
        let r = json!({"plan_sha256":"p","registry_sha256":"r","family_size":1,"rows":[
            {"gene":"A","effect":-1.0,"ci_low":-1.2,"ci_high":-0.8,"p_value":0.001,
             "q_value":0.001,"direction_matched":false,"status":"replicated"}]});
        assert!(verify_replication(&r, &registry, &json!({"fdr":0.05}), "p", "r").is_err());
    }
}
