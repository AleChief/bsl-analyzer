//! The `constructor_version_corrections` section of the platform overlay.

use std::collections::{HashMap, HashSet};

use serde_json::Value;
use stdx::case::CaseExt;

use crate::overlays::{
    extracted_type_keys, parse_version, require_only_fields, required_string, section_entries,
    OverlayError,
};

/// A correction to the `min_version` of the constructor of a type, for a type
/// whose only constructor is dated later than the release that really introduced
/// it.
#[derive(Debug)]
pub(crate) struct ConstructorVersionCorrection {
    /// The constructed type, by its Russian or English spelling.
    pub(crate) type_name: String,
    /// Replaces the extracted `min_version` of the constructor.
    pub(crate) min_version: String,
}

pub(crate) fn parse_constructor_version_corrections(
    overlay_source: &str,
) -> Result<Vec<ConstructorVersionCorrection>, OverlayError> {
    let mut seen: HashSet<String> = HashSet::new();
    let mut corrections = Vec::new();
    for (index, entry) in
        section_entries(overlay_source, "constructor_version_corrections")?.iter().enumerate()
    {
        let context = format!("constructor version correction {index}");
        let object = entry
            .as_object()
            .ok_or_else(|| OverlayError(format!("{context} must be an object")))?;
        require_only_fields(
            object,
            &["type", "min_version", "evidence_source", "rationale"],
            &context,
        )?;
        let type_name = required_string(object, "type", index)?;
        let min_version = required_string(object, "min_version", index)?;
        if parse_version(&min_version).is_none() {
            return Err(OverlayError(format!("{context} min_version must be a platform version")));
        }
        required_string(object, "evidence_source", index)?;
        required_string(object, "rationale", index)?;
        if !seen.insert(type_name.fold_lower()) {
            return Err(OverlayError(format!(
                "duplicate constructor version correction for {type_name}"
            )));
        }
        corrections.push(ConstructorVersionCorrection { type_name, min_version });
    }
    Ok(corrections)
}

/// Corrects the `min_version` of the only constructor of a type, in place. A type
/// with several constructors is skipped, because the entry names the type alone
/// and cannot say which of them it dates.
///
/// A type the corpus does not have is skipped rather than refused: the overlay
/// serves every corpus the analyzer loads. The curated entries are guarded by
/// `tests/bundled_facts.rs`. Two entries resolving to one type are refused.
pub(crate) fn apply_constructor_version_corrections(
    data: &mut Value,
    overlay_source: &str,
) -> Result<(), OverlayError> {
    let corrections = parse_constructor_version_corrections(overlay_source)?;
    if corrections.is_empty() {
        return Ok(());
    }

    let type_keys = extracted_type_keys(data);
    let mut corrected: HashMap<String, String> = HashMap::new();
    for correction in corrections {
        let Some(canonical_type) = type_keys.get(correction.type_name.fold_lower().as_str()) else {
            continue;
        };
        if let Some(previous) =
            corrected.insert(canonical_type.fold_lower(), correction.type_name.clone())
        {
            return Err(OverlayError(format!(
                "constructor version corrections {previous} and {} resolve to the same type {canonical_type}",
                correction.type_name
            )));
        }
        let Some(constructors) = data.get_mut("constructors").and_then(Value::as_array_mut) else {
            continue;
        };
        let mut matching =
            constructors.iter_mut().filter_map(Value::as_object_mut).filter(|record| {
                record
                    .get("type_name")
                    .and_then(Value::as_str)
                    .is_some_and(|name| stdx::case::eq_ignore_case(name, canonical_type))
            });
        let (Some(record), None) = (matching.next(), matching.next()) else {
            continue;
        };
        record.insert("min_version".to_owned(), Value::String(correction.min_version));
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn constructor_version_corpus() -> Value {
        json!({
            "types": [
                {"name": "ОписаниеОповещения", "english_name": "CallbackDescription", "min_version": "8.3.22"},
                {"name": "Массив", "english_name": "Array", "min_version": "8.0"}
            ],
            "constructors": [
                {"type_name": "CallbackDescription", "min_version": "8.3.22"},
                {"type_name": "Array", "min_version": "8.3.8"},
                {"type_name": "Array", "min_version": "8.3.9"}
            ]
        })
    }

    fn constructor_version_overlay(entries: Value) -> String {
        json!({
            "schema_version": 1,
            "method_parameter_overrides": [],
            "constructor_version_corrections": entries
        })
        .to_string()
    }

    fn constructor_correction(type_name: &str) -> Value {
        json!({
            "type": type_name,
            "min_version": "8.3.3",
            "evidence_source": "the platform help dates the constructor 8.3.3",
            "rationale": "the extract dates it by the release that renamed the type"
        })
    }

    #[test]
    fn a_constructor_version_correction_redates_the_only_constructor() {
        for type_name in ["CallbackDescription", "ОписаниеОповещения"] {
            let mut data = constructor_version_corpus();
            apply_constructor_version_corrections(
                &mut data,
                &constructor_version_overlay(json!([constructor_correction(type_name)])),
            )
            .unwrap();

            assert_eq!(data["constructors"][0]["min_version"], "8.3.3", "{type_name}");
            assert_eq!(data["types"][0]["min_version"], "8.3.22", "the type keeps its own date");
            assert_eq!(data["constructors"][1], constructor_version_corpus()["constructors"][1]);
        }
    }

    #[test]
    fn a_constructor_version_correction_without_one_target_leaves_the_corpus_alone() {
        for type_name in ["Array", "СовсемДругойТип"] {
            let mut data = constructor_version_corpus();
            apply_constructor_version_corrections(
                &mut data,
                &constructor_version_overlay(json!([constructor_correction(type_name)])),
            )
            .unwrap();
            assert_eq!(data, constructor_version_corpus(), "{type_name}");
        }

        let mut without_constructors = json!({"types": constructor_version_corpus()["types"]});
        let before = without_constructors.clone();
        apply_constructor_version_corrections(
            &mut without_constructors,
            &constructor_version_overlay(json!([constructor_correction("CallbackDescription")])),
        )
        .unwrap();
        assert_eq!(without_constructors, before);
    }

    #[test]
    fn a_constructor_version_correction_entry_is_checked() {
        let parse = |entries: Value| {
            parse_constructor_version_corrections(&constructor_version_overlay(entries))
                .unwrap_err()
                .to_string()
        };
        for field in ["type", "min_version", "evidence_source", "rationale"] {
            let mut entry = constructor_correction("CallbackDescription");
            entry.as_object_mut().unwrap().remove(field);
            assert_eq!(
                parse(json!([entry])),
                format!("overlay entry 0 {field} must be a non-empty string")
            );
        }

        let mut unknown = constructor_correction("CallbackDescription");
        unknown["name"] = Value::String("По умолчанию".to_owned());
        assert_eq!(
            parse(json!([unknown])),
            "constructor version correction 0 has unknown field name"
        );

        let mut bad = constructor_correction("CallbackDescription");
        bad["min_version"] = Value::String("latest".to_owned());
        assert_eq!(
            parse(json!([bad])),
            "constructor version correction 0 min_version must be a platform version"
        );

        let entry = constructor_correction("CallbackDescription");
        assert_eq!(
            parse(json!([entry, entry])),
            "duplicate constructor version correction for CallbackDescription"
        );

        let error = apply_constructor_version_corrections(
            &mut constructor_version_corpus(),
            &constructor_version_overlay(json!([
                constructor_correction("CallbackDescription"),
                constructor_correction("ОписаниеОповещения")
            ])),
        )
        .unwrap_err();
        assert_eq!(
            error.to_string(),
            "constructor version corrections CallbackDescription and ОписаниеОповещения resolve to the same type CallbackDescription"
        );
    }
}
