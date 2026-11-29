"""Configuration loading and controlled-vocabulary lookup."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPOSITORY_URL = "https://github.com/2602761453-bit/claim2nano"
VOCAB_NAMESPACE = DEFAULT_REPOSITORY_URL + "/vocab#"
NANOPUB_NAMESPACE = DEFAULT_REPOSITORY_URL + "/nanopub/"


class ConfigError(RuntimeError):
    """Raised when a required configuration file is missing or malformed."""


def _candidate_dirs() -> list[Path]:
    candidates: list[Path] = []
    env_dir = os.environ.get("CLAIM2NANO_CONFIG")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(PROJECT_ROOT / "config")
    candidates.append(Path.cwd() / "config")
    package_data = Path(__file__).resolve().parent / "config"
    candidates.append(package_data)
    return candidates


def config_dir() -> Path:
    for candidate in _candidate_dirs():
        if (candidate / "claim_types.yaml").exists() and (candidate / "relation_vocabulary.yaml").exists():
            return candidate
    searched = ", ".join(str(path) for path in _candidate_dirs())
    raise ConfigError(
        "Claim2Nano configuration directory was not found. Searched: "
        + searched
        + ". Set CLAIM2NANO_CONFIG to the directory containing claim_types.yaml."
    )


def _load_yaml(name: str) -> dict[str, Any]:
    path = config_dir() / name
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except Exception as exc:  # pragma: no cover - defensive message
        raise ConfigError(f"Could not parse {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a YAML mapping.")
    return data


@dataclass(frozen=True)
class Relation:
    id: str
    label: str
    definition: str
    synonyms: tuple[str, ...]
    direction: str | None
    causal: bool
    inverse: str | None


@dataclass
class Vocabulary:
    claim_types: dict[str, dict[str, Any]]
    relations: dict[str, Relation]
    relation_patterns: list[tuple[re.Pattern[str], Relation]] = field(default_factory=list)

    def __post_init__(self) -> None:
        patterns: list[tuple[re.Pattern[str], Relation]] = []
        for relation in self.relations.values():
            for synonym in sorted(relation.synonyms, key=len, reverse=True):
                escaped = re.escape(synonym)
                if re.match(r"[A-Za-z]", synonym):
                    # Do not classify hyphenated identifiers such as
                    # "all-cause" / "cause-specific" as causal relations.
                    pattern = re.compile(rf"(?<![A-Za-z-]){escaped}(?![A-Za-z-])", re.IGNORECASE)
                else:
                    pattern = re.compile(escaped, re.IGNORECASE)
                patterns.append((pattern, relation))
        # Longest phrases win, then the declared relation order.
        patterns.sort(key=lambda item: len(item[0].pattern), reverse=True)
        self.relation_patterns = patterns

    def classify_relation(self, text: str) -> tuple[Relation | None, str, str]:
        """Return (relation, matched phrase, natural-language predicate guess)."""
        for pattern, relation in self.relation_patterns:
            match = pattern.search(text or "")
            if match:
                return relation, match.group(0), match.group(0)
        return None, "", ""

    def relation_by_id(self, relation_id: str | None) -> Relation | None:
        if not relation_id:
            return None
        return self.relations.get(relation_id)


@dataclass
class ValidationRules:
    thresholds: dict[str, Any]
    weights: dict[str, Any]
    metadata: dict[str, Any]
    review: dict[str, Any]


@dataclass
class Settings:
    vocabulary: Vocabulary
    rules: ValidationRules
    raw: dict[str, Any] = field(default_factory=dict)


def load_settings() -> Settings:
    claim_types_raw = _load_yaml("claim_types.yaml")
    relations_raw = _load_yaml("relation_vocabulary.yaml")
    rules_raw = _load_yaml("validation_rules.yaml")

    claim_types = claim_types_raw.get("claim_types") or {}
    if not isinstance(claim_types, dict) or not claim_types:
        raise ConfigError("claim_types.yaml must define at least one claim type.")

    relations: dict[str, Relation] = {}
    for relation_id, payload in (relations_raw.get("relations") or {}).items():
        if not isinstance(payload, dict):
            raise ConfigError(f"Relation {relation_id} must be a mapping.")
        synonyms = payload.get("synonyms") or []
        relations[relation_id] = Relation(
            id=relation_id,
            label=str(payload.get("label", relation_id)),
            definition=str(payload.get("definition", "")),
            synonyms=tuple(str(item) for item in synonyms if str(item).strip()),
            direction=payload.get("direction"),
            causal=bool(payload.get("causal", False)),
            inverse=payload.get("inverse"),
        )
    if "unclassified_relationship" not in relations:
        raise ConfigError("relation_vocabulary.yaml must define unclassified_relationship.")
    if not relations["unclassified_relationship"].synonyms:
        # Keep the sentinel relation matchable without polluting natural text.
        relations["unclassified_relationship"] = Relation(
            id="unclassified_relationship",
            label="unclassified relationship",
            definition=relations["unclassified_relationship"].definition,
            synonyms=(),
            direction=None,
            causal=False,
            inverse=None,
        )

    rules = ValidationRules(
        thresholds=rules_raw.get("thresholds") or {},
        weights=rules_raw.get("weights") or {},
        metadata=rules_raw.get("metadata") or {},
        review=rules_raw.get("review") or {},
    )
    return Settings(vocabulary=Vocabulary(claim_types=claim_types, relations=relations), rules=rules, raw=rules_raw)


_SETTINGS: Settings | None = None


def get_settings(refresh: bool = False) -> Settings:
    global _SETTINGS
    if _SETTINGS is None or refresh:
        _SETTINGS = load_settings()
    return _SETTINGS
