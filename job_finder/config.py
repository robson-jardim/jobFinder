from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml


def load_config(path: str | Path = "config.yaml") -> dict[str, Any]:
    config_path = Path(path)
    with config_path.open(encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    config["_config_dir"] = str(config_path.resolve().parent)
    config.setdefault("maximum_job_age_days", 15)
    config.setdefault("minimum_score", 60)
    config.setdefault("company_sources", [])
    return expand_environment(config)


def expand_environment(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: expand_environment(item) for key, item in value.items()}
    if isinstance(value, list):
        return [expand_environment(item) for item in value]
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        return os.getenv(value[2:-1], "")
    return value


def with_overrides(config: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    updated = deepcopy(config)
    for key, value in overrides.items():
        if value is not None:
            updated[key] = value
    return updated
