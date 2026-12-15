"""Configuration loader and validator for CRM Lifecycle ETL.

Loads config/rules.yaml and fails fast with a clear error message if any
required key, threshold, weight, or canonical map is missing or invalid.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REQUIRED_TOP_LEVEL_KEYS = (
    "rules_version",
    "renewal_window_days",
    "renewal_urgent_days",
    "onboarding_days",
    "dormant_after_days",
    "mql_threshold",
    "sql_threshold",
    "enterprise_cutoff",
    "enterprise_deal_cutoff",
    "open_status_values",
    "high_severity_values",
    "open_opp_stages",
    "closed_won_stage",
    "closed_lost_stage",
    "activity_weights",
    "activity_type_caps",
    "max_lead_score",
    "recency_decay",
    "precedence_rules",
    "canonical_maps",
)

REQUIRED_CANONICAL_MAPS = (
    "country",
    "lead_status",
    "activity_type",
    "opp_stage",
    "ticket_status",
    "ticket_severity",
)


class ConfigError(ValueError):
    """Raised when config/rules.yaml is missing required keys or has bad values."""


def load_rules(rules_path: Path) -> dict[str, Any]:
    """Load and validate rules configuration from YAML."""
    if not rules_path.exists():
        raise ConfigError(f"Rules file not found: {rules_path}")

    raw_text = rules_path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    if not isinstance(data, dict):
        raise ConfigError(f"Rules file must be a YAML mapping: {rules_path}")

    missing = [key for key in REQUIRED_TOP_LEVEL_KEYS if key not in data]
    if missing:
        raise ConfigError(f"Missing required config keys in {rules_path}: {missing}")

    _validate_numeric_thresholds(data)
    _validate_scoring(data)
    _validate_precedence_rules(data)
    _validate_canonical_maps(data)
    return data


def _validate_numeric_thresholds(data: dict[str, Any]) -> None:
    """Validate positive/ordered lifecycle windows and thresholds."""
    non_neg_keys = (
        "renewal_window_days",
        "renewal_urgent_days",
        "onboarding_days",
        "dormant_after_days",
        "mql_threshold",
        "sql_threshold",
        "enterprise_cutoff",
        "enterprise_deal_cutoff",
        "max_lead_score",
    )
    for key in non_neg_keys:
        val = data[key]
        if not isinstance(val, (int, float)) or isinstance(val, bool) or val < 0:
            raise ConfigError(f"Config '{key}' must be a non-negative number, got {val!r}")

    if data["mql_threshold"] > data["sql_threshold"]:
        raise ConfigError("Config 'mql_threshold' cannot exceed 'sql_threshold'")
    if data["renewal_urgent_days"] > data["renewal_window_days"]:
        raise ConfigError("Config 'renewal_urgent_days' cannot exceed 'renewal_window_days'")


def _validate_scoring(data: dict[str, Any]) -> None:
    """Validate activity weights, caps, and recency decay buckets."""
    weights = data["activity_weights"]
    caps = data["activity_type_caps"]
    if not isinstance(weights, dict) or not weights:
        raise ConfigError("Config 'activity_weights' must be a non-empty mapping")
    if not isinstance(caps, dict):
        raise ConfigError("Config 'activity_type_caps' must be a mapping")

    for act_type, weight in weights.items():
        if not isinstance(weight, (int, float)) or weight < 0:
            raise ConfigError(f"Invalid weight for '{act_type}': {weight!r}")
        if act_type not in caps or caps[act_type] < 0:
            raise ConfigError(f"Missing or invalid cap in 'activity_type_caps' for '{act_type}'")

    decay = data["recency_decay"]
    if not isinstance(decay, list) or not decay:
        raise ConfigError("Config 'recency_decay' must be a non-empty list")
    for idx, bucket in enumerate(decay):
        if "max_days" not in bucket or "multiplier" not in bucket:
            raise ConfigError(f"recency_decay[{idx}] must have 'max_days' and 'multiplier'")
        if bucket["multiplier"] < 0:
            raise ConfigError(f"recency_decay[{idx}].multiplier must be >= 0")


def _validate_precedence_rules(data: dict[str, Any]) -> None:
    """Validate ordered precedence rules."""
    rules = data["precedence_rules"]
    if not isinstance(rules, list) or not rules:
        raise ConfigError("Config 'precedence_rules' must be a non-empty list")
    seen_ids: set[str] = set()
    for idx, rule in enumerate(rules):
        for field in ("rule_id", "stage", "team", "default_priority"):
            if not rule.get(field):
                raise ConfigError(f"precedence_rules[{idx}] missing '{field}'")
        rid = rule["rule_id"]
        if rid in seen_ids:
            raise ConfigError(f"Duplicate rule_id in precedence_rules: {rid}")
        seen_ids.add(rid)


def _validate_canonical_maps(data: dict[str, Any]) -> None:
    """Validate canonical value maps."""
    cmaps = data["canonical_maps"]
    if not isinstance(cmaps, dict):
        raise ConfigError("Config 'canonical_maps' must be a mapping")
    for map_name in REQUIRED_CANONICAL_MAPS:
        if not isinstance(cmaps.get(map_name), dict) or not cmaps[map_name]:
            raise ConfigError(f"canonical_maps.{map_name} must be a non-empty mapping")
