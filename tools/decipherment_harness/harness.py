"""Dependency-free corpus diagnostics and explicit contamination metadata.

These statistics describe token structure only. They do not infer meanings or
establish a decipherment.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from itertools import accumulate
import json
import math
from pathlib import Path
import random
from typing import Any


MAX_TOKENS = 100_000
MAX_TEXT_CHARACTERS = 1_000_000
MAX_NGRAM = 16
MAX_POSITION_BINS = 100
MAX_SURROGATE_REPLICATES = 1_000
MAX_SURROGATE_WORK = 1_000_000

CONTAMINATION_CLASSES = {
    "C0_SESSION_BLIND",
    "C1_PARTIAL_LEXICON",
    "C2_RETROSPECTIVE",
    "C3_EDITORIAL_DEPENDENT",
    "C4_UNKNOWN",
}
EXPOSURE_STATES = {"WITHHELD", "EXPOSED", "UNKNOWN"}


class HarnessError(ValueError):
    """Invalid corpus, analysis request, or contamination metadata."""


def _tokens(values: Sequence[str]) -> list[str]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise HarnessError("tokens must be a sequence of strings")
    if len(values) > MAX_TOKENS:
        raise HarnessError(f"token count exceeds limit of {MAX_TOKENS}")
    result = []
    for token in values:
        if not isinstance(token, str) or not token or any(char.isspace() for char in token):
            raise HarnessError("each token must be a non-empty string without whitespace")
        result.append(token)
    return result


def tokenize(text: str) -> list[str]:
    """Split on Unicode whitespace without rewriting corpus characters."""

    if not isinstance(text, str):
        raise HarnessError("text must be a string")
    if len(text) > MAX_TEXT_CHARACTERS:
        raise HarnessError(f"text length exceeds limit of {MAX_TEXT_CHARACTERS}")
    return _tokens(text.split())


def unigram_entropy_bits(tokens: Sequence[str]) -> float:
    values = _tokens(tokens)
    if not values:
        return 0.0
    counts = Counter(values)
    total = len(values)
    return -sum((count / total) * math.log2(count / total) for count in counts.values())


def conditional_entropy_bits(tokens: Sequence[str]) -> float:
    """Calculate H(next token | current token) over observed adjacent pairs."""

    values = _tokens(tokens)
    if len(values) < 2:
        return 0.0
    transitions: dict[str, Counter[str]] = defaultdict(Counter)
    for current, following in zip(values, values[1:]):
        transitions[current][following] += 1
    pair_count = len(values) - 1
    entropy = 0.0
    for following_counts in transitions.values():
        outgoing = sum(following_counts.values())
        context_weight = outgoing / pair_count
        entropy -= context_weight * sum(
            (count / outgoing) * math.log2(count / outgoing)
            for count in following_counts.values()
        )
    return entropy


def ngram_counts(tokens: Sequence[str], n: int) -> Counter[tuple[str, ...]]:
    values = _tokens(tokens)
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_NGRAM:
        raise HarnessError(f"n must be an integer between 1 and {MAX_NGRAM}")
    return Counter(tuple(values[index:index + n]) for index in range(len(values) - n + 1))


def positional_profiles(tokens: Sequence[str], bins: int = 10) -> dict[str, list[int]]:
    values = _tokens(tokens)
    if isinstance(bins, bool) or not isinstance(bins, int) or not 1 <= bins <= MAX_POSITION_BINS:
        raise HarnessError(f"bins must be an integer between 1 and {MAX_POSITION_BINS}")
    profiles = {token: [0] * bins for token in sorted(set(values))}
    length = len(values)
    for index, token in enumerate(values):
        position_bin = min(bins - 1, index * bins // length)
        profiles[token][position_bin] += 1
    return profiles


def _ranked_ngrams(counts: Counter[tuple[str, ...]]) -> list[dict[str, Any]]:
    return [
        {"tokens": list(gram), "count": count}
        for gram, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def repetition_statistics(tokens: Sequence[str], max_n: int = 3) -> dict[str, list[dict[str, Any]]]:
    if isinstance(max_n, bool) or not isinstance(max_n, int) or not 1 <= max_n <= MAX_NGRAM:
        raise HarnessError(f"max_n must be an integer between 1 and {MAX_NGRAM}")
    result = {}
    for n in range(1, max_n + 1):
        repeated = Counter({gram: count for gram, count in ngram_counts(tokens, n).items() if count > 1})
        result[str(n)] = _ranked_ngrams(repeated)
    return result


def analyze_tokens(tokens: Sequence[str], max_n: int = 3, position_bins: int = 10) -> dict[str, Any]:
    values = _tokens(tokens)
    if isinstance(max_n, bool) or not isinstance(max_n, int) or not 1 <= max_n <= MAX_NGRAM:
        raise HarnessError(f"max_n must be an integer between 1 and {MAX_NGRAM}")
    return {
        "token_count": len(values),
        "inventory_size": len(set(values)),
        "unigram_entropy_bits": unigram_entropy_bits(values),
        "conditional_entropy_bits": conditional_entropy_bits(values),
        "ngram_counts": {
            str(n): _ranked_ngrams(ngram_counts(values, n))
            for n in range(1, max_n + 1)
        },
        "positional_profiles": positional_profiles(values, position_bins),
        "repeated_sequences": repetition_statistics(values, max_n),
    }


def shuffled_surrogate(tokens: Sequence[str], seed: int) -> list[str]:
    values = _tokens(tokens)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise HarnessError("seed must be an integer")
    result = list(values)
    random.Random(seed).shuffle(result)
    return result


def first_order_markov_surrogate(tokens: Sequence[str], seed: int) -> list[str]:
    """Sample a fixed-length circular first-order Markov surrogate.

    The transition table includes the last-to-first pair so every observed
    token has an outgoing transition. The first token is sampled from the
    observed unigram distribution.
    """

    values = _tokens(tokens)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise HarnessError("seed must be an integer")
    if not values:
        return []
    return _sample_markov(len(values), seed, *_markov_tables(values))


def _weighted_table(counts):
    choices = sorted(counts)
    return choices, list(accumulate(counts[token] for token in choices))


def _markov_tables(values):
    transitions: dict[str, Counter[str]] = defaultdict(Counter)
    for current, following in zip(values, values[1:] + values[:1]):
        transitions[current][following] += 1
    initial = _weighted_table(Counter(values))
    return initial, {key: _weighted_table(row) for key, row in transitions.items()}


def _sample_markov(length, seed, initial, transitions):
    rng = random.Random(seed)
    result = []
    table = initial
    for _ in range(length):
        choices, weights = table
        token = rng.choices(choices, cum_weights=weights, k=1)[0]
        result.append(token)
        table = transitions[token]
    return result


def generate_null_models(
    tokens: Sequence[str],
    replicates: int,
    seed: int,
) -> list[dict[str, Any]]:
    values = _tokens(tokens)
    if (
        isinstance(replicates, bool)
        or not isinstance(replicates, int)
        or not 1 <= replicates <= MAX_SURROGATE_REPLICATES
    ):
        raise HarnessError(f"replicates must be between 1 and {MAX_SURROGATE_REPLICATES}")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise HarnessError("seed must be an integer")
    if len(values) * replicates * 2 > MAX_SURROGATE_WORK:
        raise HarnessError("requested surrogate work exceeds resource limit")
    result = []
    tables = _markov_tables(values)
    for index in range(replicates):
        shuffle_seed = seed + index * 2
        markov_seed = shuffle_seed + 1
        result.append({
            "model": "SHUFFLED",
            "seed": shuffle_seed,
            "tokens": shuffled_surrogate(values, shuffle_seed),
        })
        result.append({
            "model": "FIRST_ORDER_MARKOV_CIRCULAR",
            "seed": markov_seed,
            "tokens": _sample_markov(len(values), markov_seed, *tables),
        })
    return result


def comparator_difference_vector(
    observed: Mapping[str, int | float],
    comparator: Mapping[str, int | float],
) -> dict[str, float]:
    if not isinstance(observed, Mapping) or not isinstance(comparator, Mapping):
        raise HarnessError("observed and comparator values must be mappings")
    if any(not isinstance(key, str) or not key for key in (*observed.keys(), *comparator.keys())):
        raise HarnessError("metric keys must be non-empty strings")
    if set(observed) != set(comparator):
        raise HarnessError("observed and comparator metrics must have identical keys")
    differences = {}
    for key in sorted(observed):
        values = (observed[key], comparator[key])
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in values):
            raise HarnessError(f"metric {key} values must be finite numbers")
        try:
            numeric_values = (float(values[0]), float(values[1]))
        except (OverflowError, ValueError) as exc:
            raise HarnessError(f"metric {key} values must be finite numbers") from exc
        if not all(math.isfinite(value) for value in numeric_values):
            raise HarnessError(f"metric {key} values must be finite numbers")
        difference = numeric_values[0] - numeric_values[1]
        if not math.isfinite(difference):
            raise HarnessError(f"metric {key} difference is not finite")
        differences[key] = difference
    return differences


def validate_contamination(metadata: Any) -> dict[str, Any]:
    required = {
        "contamination_class",
        "target_translation_exposure",
        "partial_lexicon_used",
        "editorial_material_used",
        "notes",
    }
    if not isinstance(metadata, dict):
        raise HarnessError("contamination metadata must be an object")
    if any(not isinstance(key, str) for key in metadata):
        raise HarnessError("contamination metadata keys must be strings")
    missing = required - set(metadata)
    extra = set(metadata) - required
    if missing or extra:
        raise HarnessError(
            f"contamination metadata fields invalid; missing={sorted(missing)}, extra={sorted(extra)}"
        )
    contamination_class = metadata["contamination_class"]
    exposure = metadata["target_translation_exposure"]
    if not isinstance(contamination_class, str) or contamination_class not in CONTAMINATION_CLASSES:
        raise HarnessError("unsupported contamination_class")
    if not isinstance(exposure, str) or exposure not in EXPOSURE_STATES:
        raise HarnessError("unsupported target_translation_exposure")
    for field in ("partial_lexicon_used", "editorial_material_used"):
        if not isinstance(metadata[field], bool):
            raise HarnessError(f"{field} must be a boolean")
    if not isinstance(metadata["notes"], str) or not metadata["notes"].strip():
        raise HarnessError("contamination notes must be non-empty")

    consistency = {
        "C0_SESSION_BLIND": (
            exposure == "WITHHELD"
            and not metadata["partial_lexicon_used"]
            and not metadata["editorial_material_used"]
        ),
        "C1_PARTIAL_LEXICON": exposure == "WITHHELD" and metadata["partial_lexicon_used"],
        "C2_RETROSPECTIVE": exposure == "EXPOSED",
        "C3_EDITORIAL_DEPENDENT": metadata["editorial_material_used"],
        "C4_UNKNOWN": exposure == "UNKNOWN",
    }
    if not consistency[contamination_class]:
        raise HarnessError("contamination metadata conflicts with its class")
    claim_ceiling = {
        "C0_SESSION_BLIND": "SESSION_BLIND; MODEL_TRAINING_CONTAMINATION_UNRESOLVED",
        "C1_PARTIAL_LEXICON": "PARTIAL_LEXICON; NOT_FULLY_BLIND",
        "C2_RETROSPECTIVE": "NOT_BLIND_DECIPHERMENT",
        "C3_EDITORIAL_DEPENDENT": "NOT_BLIND_DECIPHERMENT",
        "C4_UNKNOWN": "BLINDNESS_UNDETERMINED",
    }[contamination_class]
    return {
        **metadata,
        "blind_decipherment_claim_allowed": False,
        "claim_ceiling": claim_ceiling,
    }


def validate_benchmark_manifest(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise HarnessError("benchmark manifest must be an object")
    if any(not isinstance(key, str) for key in data):
        raise HarnessError("benchmark manifest keys must be strings")
    required = {"schema_version", "corpus_id", "tokens", "contamination"}
    missing = required - set(data)
    extra = set(data) - required
    if missing or extra:
        raise HarnessError(f"manifest fields invalid; missing={sorted(missing)}, extra={sorted(extra)}")
    if data["schema_version"] != "1.0":
        raise HarnessError("unsupported benchmark schema_version")
    corpus_id = data["corpus_id"]
    if not isinstance(corpus_id, str) or not corpus_id.strip():
        raise HarnessError("corpus_id must be a non-empty string")
    values = _tokens(data["tokens"])
    return {
        "schema_version": "1.0",
        "corpus_id": corpus_id,
        "contamination": validate_contamination(data["contamination"]),
        "diagnostics": analyze_tokens(values),
        "semantic_decipherment_claim": False,
    }


def load_manifest(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise HarnessError("unable to read valid benchmark JSON") from exc
    return validate_benchmark_manifest(data)


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise HarnessError(f"duplicate JSON field: {key}")
        result[key] = value
    return result
