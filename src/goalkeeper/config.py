"""Configuration loading. Resolves project root and settings.yaml, including the
deterministic urgency coefficients that `goalkeeper tune` may rewrite."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

_PLACEHOLDER_PROJECTS = {"", "your-gcp-project-id", "YOUR_GCP_PROJECT"}


def project_root() -> Path:
    # src/goalkeeper/config.py -> project root is three parents up.
    return Path(__file__).resolve().parents[2]


def _adc_quota_project() -> str | None:
    """Fall back to the Application Default Credentials quota project, so the tool runs
    locally with zero config and the committed settings.yaml can stay free of a real ID."""
    path = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
    try:
        return json.loads(path.read_text()).get("quota_project_id")
    except (OSError, json.JSONDecodeError):
        return None


def _resolve_project(yaml_value: str | None) -> str:
    """Project precedence: GOOGLE_CLOUD_PROJECT env > settings.yaml > ADC quota project."""
    env = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if env:
        return env
    if yaml_value and yaml_value not in _PLACEHOLDER_PROJECTS:
        return yaml_value
    adc = _adc_quota_project()
    if adc:
        return adc
    raise RuntimeError(
        "No GCP project configured. Set vertex.project in config/settings.yaml, export "
        "GOOGLE_CLOUD_PROJECT, or run `gcloud auth application-default login`."
    )


class VertexConfig(BaseModel):
    project: str
    location: str = "us-central1"
    model: str = "gemini-2.5-pro"
    fast_model: str = "gemini-2.5-flash"


class RuntimeConfig(BaseModel):
    cache_ttl_hours: int = 24
    db_path: str = ".cache/goalkeeper.db"


class UrgencyConfig(BaseModel):
    """Coefficients for the deterministic urgency polynomial (see urgency.py)."""

    due: float = 12.0
    due_horizon_days: int = 14
    overdue: float = 6.0
    priority_high: float = 6.0
    priority_medium: float = 3.9
    priority_low: float = 1.8
    age: float = 2.0
    age_horizon_days: int = 30
    active: float = 4.0
    blocking: float = 5.0
    blocked: float = -5.0
    tag_next: float = 8.0
    goal_priority: float = 3.0


class Settings(BaseModel):
    vertex: VertexConfig
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)
    urgency: UrgencyConfig = Field(default_factory=UrgencyConfig)

    @property
    def db_full_path(self) -> Path:
        return _resolve(self.runtime.db_path)

    @property
    def cache_dir(self) -> Path:
        return _resolve(".cache")


def _resolve(rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else project_root() / p


def _settings_path() -> Path:
    return project_root() / "config" / "settings.yaml"


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    raw = yaml.safe_load(_settings_path().read_text())
    raw.setdefault("vertex", {})
    raw["vertex"]["project"] = _resolve_project(raw["vertex"].get("project"))
    return Settings(**raw)


def save_urgency(coeffs: UrgencyConfig) -> None:
    """Persist updated urgency coefficients back to settings.yaml (used by `tune`).

    Rewrites only the `urgency:` block, preserving the rest of the file's content, then
    clears the settings cache so the next load reflects the change.
    """
    path = _settings_path()
    raw = yaml.safe_load(path.read_text())
    raw["urgency"] = coeffs.model_dump()
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    load_settings.cache_clear()
