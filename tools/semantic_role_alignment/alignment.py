"""Validate explicit token, phrase, and semantic-role translation annotations.

The validator checks annotation structure and references. It does not infer
translations or score historical correctness.
"""

from __future__ import annotations

from pathlib import Path
import json
import re
from typing import Any


SCHEMA_PATH = Path(__file__).with_name("alignment.schema.json")
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
ROLE_TYPES = set(SCHEMA["$defs"]["role"]["enum"])
ALIGNMENT_TYPES = set(SCHEMA["$defs"]["alignmentType"]["enum"])
AMBIGUITY_CLASSES = {
    "LEXICAL_SENSE",
    "ROLE_ASSIGNMENT",
    "SEGMENTATION",
    "MANUSCRIPT_VARIANT",
    "SCOPE",
    "OTHER",
}
KINDS = {"RECONSTRUCTED", "PUBLISHED"}
SOURCE_CLASSES = {
    "PRIMARY_WITNESS",
    "EDITION",
    "SECONDARY_TRANSLATION",
    "MODERN_RECONSTRUCTION",
    "SYNTHETIC",
    "UNKNOWN",
}
VARIANT_DEPENDENCY_STATUSES = {"INDEPENDENT", "DEPENDENT", "UNKNOWN"}
ROLE_STATUSES = {"SUPPLIED", "OMITTED", "AMBIGUOUS", "ADDED"}
ID_PATTERN = re.compile(SCHEMA["$defs"]["id"]["pattern"])


class AlignmentError(ValueError):
    """Invalid semantic-role alignment annotation."""


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise AlignmentError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _object(value: Any, required: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AlignmentError("expected an object")
    keys = set(value)
    missing = required - keys
    extra = keys - required
    if missing:
        raise AlignmentError(f"missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise AlignmentError(f"unsupported fields: {', '.join(sorted(extra))}")
    return value


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AlignmentError(f"{field} must be a nonblank string")
    return value


def _identifier(value: Any, field: str) -> str:
    text = _text(value, field)
    if not ID_PATTERN.fullmatch(text):
        raise AlignmentError(f"{field} has an invalid identifier")
    return text


def _unique_ids(items: Any, field: str) -> dict[str, dict[str, Any]]:
    if not isinstance(items, list):
        raise AlignmentError(f"{field} must be an array")
    if not items:
        raise AlignmentError(f"{field} must not be empty")
    indexed: dict[str, dict[str, Any]] = {}
    for item in items:
        record = _object(item, {"id", "text"} if field.endswith("tokens") else {"id", "token_ids"})
        item_id = _identifier(record["id"], f"{field}.id")
        if item_id in indexed:
            raise AlignmentError(f"{field} IDs must be unique")
        if field.endswith("tokens"):
            _text(record["text"], f"{field}.text")
        else:
            refs = record["token_ids"]
            if not isinstance(refs, list) or not refs:
                raise AlignmentError(f"{field}.token_ids must be a non-empty array")
            for reference in refs:
                _identifier(reference, f"{field}.token_ids item")
            if len(set(refs)) != len(refs):
                raise AlignmentError(f"{field}.token_ids must be unique")
        indexed[item_id] = record
    return indexed


def _validate_alignment_records(
    records: Any,
    field: str,
    source_ids: set[str],
    target_ids: set[str],
    source_key: str,
    target_key: str,
) -> list[dict[str, Any]]:
    if not isinstance(records, list):
        raise AlignmentError(f"{field} must be an array")
    validated = []
    seen: set[tuple[tuple[str, ...], tuple[str, ...], str]] = set()
    for item in records:
        alignment = _object(item, {source_key, target_key, "alignment_type"})
        sources = alignment[source_key]
        targets = alignment[target_key]
        if not isinstance(sources, list) or not isinstance(targets, list):
            raise AlignmentError(f"{field} references must be arrays")
        for reference in sources:
            _identifier(reference, f"{field}.{source_key} item")
        for reference in targets:
            _identifier(reference, f"{field}.{target_key} item")
        if len(set(sources)) != len(sources) or len(set(targets)) != len(targets):
            raise AlignmentError(f"{field} references must be unique within an alignment")
        if not set(sources).issubset(source_ids) or not set(targets).issubset(target_ids):
            raise AlignmentError(f"{field} contains an unknown token or phrase reference")
        kind = alignment["alignment_type"]
        if not isinstance(kind, str) or kind not in ALIGNMENT_TYPES:
            raise AlignmentError(f"{field} has an unsupported alignment_type")
        if kind == "OMITTED":
            valid_shape = bool(sources) and not targets
        elif kind == "ADDED":
            valid_shape = not sources and bool(targets)
        else:
            valid_shape = bool(sources) and bool(targets)
        if not valid_shape:
            raise AlignmentError(f"{field} references conflict with alignment_type")
        key = (tuple(sources), tuple(targets), kind)
        if key in seen:
            raise AlignmentError(f"{field} contains a duplicate alignment")
        seen.add(key)
        validated.append(alignment)
    return validated


def _validate_source(source: Any) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], set[str]]:
    source = _object(
        source,
        {"source_reference", "tokens", "phrases", "semantic_roles", "manuscript_variants"},
    )
    _text(source["source_reference"], "source.source_reference")
    source_tokens = _unique_ids(source["tokens"], "source.tokens")
    source_phrases = _unique_ids(source["phrases"], "source.phrases")
    for phrase in source_phrases.values():
        if not set(phrase["token_ids"]).issubset(source_tokens):
            raise AlignmentError("source phrase references an unknown token")

    roles = source["semantic_roles"]
    if not isinstance(roles, list) or not roles:
        raise AlignmentError("source.semantic_roles must be a non-empty array")
    source_roles: dict[str, dict[str, Any]] = {}
    for item in roles:
        role = _object(item, {"concept_id", "role", "source_phrase_ids"})
        concept_id = _identifier(role["concept_id"], "source semantic concept_id")
        if concept_id in source_roles:
            raise AlignmentError("source concept IDs must be unique")
        role_type = role["role"]
        if not isinstance(role_type, str) or role_type not in ROLE_TYPES:
            raise AlignmentError("unsupported semantic role")
        phrase_ids = role["source_phrase_ids"]
        if not isinstance(phrase_ids, list) or not phrase_ids:
            raise AlignmentError("source_phrase_ids must be a non-empty array")
        for phrase_id in phrase_ids:
            _identifier(phrase_id, "source_phrase_ids item")
        if len(set(phrase_ids)) != len(phrase_ids):
            raise AlignmentError("source_phrase_ids must be unique")
        if not set(phrase_ids).issubset(source_phrases):
            raise AlignmentError("semantic role references an unknown source phrase")
        source_roles[concept_id] = role

    variants = source["manuscript_variants"]
    if not isinstance(variants, list):
        raise AlignmentError("source.manuscript_variants must be an array")
    variant_ids: set[str] = set()
    for variant in variants:
        variant = _object(variant, {"id", "description"})
        variant_id = _identifier(variant["id"], "manuscript variant id")
        _text(variant["description"], "manuscript variant description")
        if variant_id in variant_ids:
            raise AlignmentError("manuscript variant IDs must be unique")
        variant_ids.add(variant_id)
    return source_tokens, source_phrases, source_roles, variant_ids


def _validate_role_alignments(
    records: Any,
    source_roles: dict[str, dict[str, Any]],
    target_phrases: dict[str, dict[str, Any]],
    variant_ids: set[str],
) -> dict[str, dict[str, Any]]:
    if not isinstance(records, list):
        raise AlignmentError("role_alignments must be an array")
    aligned: dict[str, dict[str, Any]] = {}
    added_roles: set[tuple[str, tuple[str, ...]]] = set()
    for item in records:
        role_alignment = _object(
            item,
            {
                "source_concept_id",
                "role",
                "status",
                "target_phrase_ids",
                "ambiguity_class",
                "manuscript_variant_dependency",
            },
        )
        source_concept = role_alignment["source_concept_id"]
        role = role_alignment["role"]
        status = role_alignment["status"]
        targets = role_alignment["target_phrase_ids"]
        ambiguity = role_alignment["ambiguity_class"]
        dependency = _object(
            role_alignment["manuscript_variant_dependency"],
            {"status", "variant_ids"},
        )
        dependency_status = dependency["status"]
        dependency_ids = dependency["variant_ids"]
        if not isinstance(role, str) or role not in ROLE_TYPES:
            raise AlignmentError("unsupported semantic role")
        if not isinstance(status, str) or status not in ROLE_STATUSES:
            raise AlignmentError("unsupported semantic-role status")
        if not isinstance(targets, list):
            raise AlignmentError("target_phrase_ids must be an array")
        for target in targets:
            _identifier(target, "target phrase id")
        if len(set(targets)) != len(targets) or not set(targets).issubset(target_phrases):
            raise AlignmentError("target_phrase_ids must be unique known phrases")
        if not isinstance(dependency_status, str) or dependency_status not in VARIANT_DEPENDENCY_STATUSES:
            raise AlignmentError("unsupported manuscript variant dependency status")
        if not isinstance(dependency_ids, list):
            raise AlignmentError("variant_ids must be an array")
        for variant_id in dependency_ids:
            _identifier(variant_id, "variant dependency id")
        if len(set(dependency_ids)) != len(dependency_ids) or not set(dependency_ids).issubset(variant_ids):
            raise AlignmentError("variant dependency references an unknown or duplicate variant")
        if dependency_status == "DEPENDENT" and not dependency_ids:
            raise AlignmentError("dependent annotations must name a manuscript variant")
        if dependency_status != "DEPENDENT" and dependency_ids:
            raise AlignmentError("only dependent annotations may name manuscript variants")
        if status == "AMBIGUOUS":
            if not isinstance(ambiguity, str) or ambiguity not in AMBIGUITY_CLASSES or not targets:
                raise AlignmentError("ambiguous roles require a class and candidate target phrase")
        elif ambiguity is not None:
            raise AlignmentError("ambiguity_class is only allowed for ambiguous roles")
        if status == "SUPPLIED" and not targets:
            raise AlignmentError("supplied roles require a target phrase")
        if status == "OMITTED" and targets:
            raise AlignmentError("omitted roles cannot have target phrases")
        if status == "ADDED":
            if source_concept is not None or not targets:
                raise AlignmentError("added roles require target phrases and no source concept")
            added_key = (role, tuple(targets))
            if added_key in added_roles:
                raise AlignmentError("duplicate added semantic role")
            added_roles.add(added_key)
            continue
        if source_concept is None:
            raise AlignmentError("non-added roles require a source concept")
        source_concept = _identifier(source_concept, "source_concept_id")
        if source_concept not in source_roles:
            raise AlignmentError("role alignment references an unknown source concept")
        if role != source_roles[source_concept]["role"]:
            raise AlignmentError("role alignment type conflicts with source concept role")
        if source_concept in aligned:
            raise AlignmentError("each source concept must have exactly one role alignment")
        aligned[source_concept] = role_alignment
    if set(aligned) != set(source_roles):
        raise AlignmentError("every source semantic role must have one alignment per translation")
    return aligned


def validate_alignment(data: Any) -> dict[str, Any]:
    record = _object(data, {"schema_version", "passage_id", "source", "translations"})
    if record["schema_version"] != SCHEMA["properties"]["schema_version"]["const"]:
        raise AlignmentError("unsupported schema_version")
    passage_id = _identifier(record["passage_id"], "passage_id")
    source_tokens, source_phrases, source_roles, variant_ids = _validate_source(record["source"])
    translations = record["translations"]
    if not isinstance(translations, list) or len(translations) < 2:
        raise AlignmentError("translations must contain at least two records")

    seen_translation_ids: set[str] = set()
    seen_kinds: set[str] = set()
    reports: list[dict[str, Any]] = []
    role_statuses: dict[str, dict[str, str]] = {
        concept_id: {} for concept_id in source_roles
    }
    for item in translations:
        translation = _object(
            item,
            {
                "translation_id",
                "kind",
                "source_reference",
                "source_class",
                "manuscript_variant_id",
                "tokens",
                "phrases",
                "token_alignments",
                "phrase_alignments",
                "role_alignments",
            },
        )
        translation_id = _identifier(translation["translation_id"], "translation_id")
        if translation_id in seen_translation_ids:
            raise AlignmentError("translation IDs must be unique")
        seen_translation_ids.add(translation_id)
        kind = translation["kind"]
        if not isinstance(kind, str) or kind not in KINDS:
            raise AlignmentError("translation kind must be PUBLISHED or RECONSTRUCTED")
        seen_kinds.add(kind)
        _text(translation["source_reference"], "translation.source_reference")
        source_class = translation["source_class"]
        if not isinstance(source_class, str) or source_class not in SOURCE_CLASSES:
            raise AlignmentError("unsupported translation source_class")
        variant_id = translation["manuscript_variant_id"]
        if variant_id is not None:
            _identifier(variant_id, "manuscript_variant_id")
            if variant_id not in variant_ids:
                raise AlignmentError("translation references an unknown manuscript variant")

        target_tokens = _unique_ids(translation["tokens"], "translation.tokens")
        target_phrases = _unique_ids(translation["phrases"], "translation.phrases")
        for phrase in target_phrases.values():
            if not set(phrase["token_ids"]).issubset(target_tokens):
                raise AlignmentError("translation phrase references an unknown token")
        token_alignments = _validate_alignment_records(
            translation["token_alignments"],
            "token_alignments",
            set(source_tokens),
            set(target_tokens),
            "source_token_ids",
            "target_token_ids",
        )
        phrase_alignments = _validate_alignment_records(
            translation["phrase_alignments"],
            "phrase_alignments",
            set(source_phrases),
            set(target_phrases),
            "source_phrase_ids",
            "target_phrase_ids",
        )
        aligned_roles = _validate_role_alignments(
            translation["role_alignments"], source_roles, target_phrases, variant_ids
        )
        for concept_id, alignment in aligned_roles.items():
            role_statuses[concept_id][translation_id] = alignment["status"]
        reports.append(
            {
                "translation_id": translation_id,
                "kind": kind,
                "source_reference": translation["source_reference"],
                "source_class": source_class,
                "manuscript_variant_id": variant_id,
                "token_alignments": token_alignments,
                "phrase_alignments": phrase_alignments,
                "role_alignments": translation["role_alignments"],
                "semantic_role_counts": {
                    status: sum(
                        1 for alignment in translation["role_alignments"]
                        if alignment["status"] == status
                    )
                    for status in sorted(ROLE_STATUSES)
                },
            }
        )
    if seen_kinds != KINDS:
        raise AlignmentError("at least one PUBLISHED and one RECONSTRUCTED translation are required")
    return {
        "passage_id": passage_id,
        "translations": reports,
        "semantic_role_comparison": [
            {
                "source_concept_id": concept_id,
                "role": role["role"],
                "by_translation": role_statuses[concept_id],
            }
            for concept_id, role in source_roles.items()
        ],
        "lexical_accuracy_score": None,
        "claim_state": "HYPOTHESIS",
    }


def load_alignment(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except AlignmentError:
        raise
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise AlignmentError("unable to read valid alignment JSON") from exc
    return validate_alignment(data)
