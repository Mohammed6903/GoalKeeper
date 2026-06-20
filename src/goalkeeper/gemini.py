"""Vertex AI / Gemini client helpers. Centralizes env setup so the judgment modules share it."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from google import genai

from .config import load_settings

_PLACEHOLDER_PROJECTS = {"", "your-gcp-project-id", "main-project-497019"}


def resolve_project() -> str:
    """Resolve the GCP project: explicit config value wins, else $GOOGLE_CLOUD_PROJECT,
    else the ADC quota project. Lets settings.yaml ship without a hardcoded project."""
    configured = load_settings().vertex.project
    if configured and configured not in _PLACEHOLDER_PROJECTS:
        return configured
    env = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if env:
        return env
    adc = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
    try:
        return json.loads(adc.read_text()).get("quota_project_id") or configured
    except (OSError, json.JSONDecodeError):
        return configured


def configure_vertex_env() -> None:
    """Set the env vars google-genai reads for Vertex mode. Idempotent."""
    s = load_settings().vertex
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "True")
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT", resolve_project())
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", s.location)


@lru_cache(maxsize=1)
def get_client() -> genai.Client:
    s = load_settings().vertex
    return genai.Client(vertexai=True, project=resolve_project(), location=s.location)
