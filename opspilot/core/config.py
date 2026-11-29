"""Configuration loader: business rules from config/rules.yaml, runtime settings from env.

Principle: "config over code". Rule functions never hard-code regulatory numbers;
they read them from here so a compliance officer can see (and later change) every
value in one place, with its source.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = PROJECT_ROOT / "config" / "rules.yaml"
DATA_DIR = PROJECT_ROOT / "data"
SAMPLES_DIR = PROJECT_ROOT / "opspilot" / "data_gen" / "samples"

META_KEYS = ("source", "verified_on", "note")

try:  # .env is optional
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:  # pragma: no cover
    pass


@lru_cache(maxsize=4)
def load_rules(path: str | None = None) -> dict[str, Any]:
    """Load and validate rules.yaml. Cached; call `load_rules.cache_clear()` to reload."""
    p = Path(path) if path else RULES_PATH
    with p.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{p} must contain a mapping at the top level")
    for block, body in data.items():
        if not isinstance(body, dict):
            raise ValueError(f"rules block '{block}' must be a mapping")
        missing = [k for k in META_KEYS if k not in body]
        if missing:
            raise ValueError(f"rules block '{block}' is missing {missing}")
    return data


def rule(dotted_key: str, default: Any = ...) -> Any:
    """Fetch one rule value, e.g. rule("sip.consecutive_failures_to_cancel")."""
    node: Any = load_rules()
    for part in dotted_key.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif default is not ...:
            return default
        else:
            raise KeyError(f"Unknown rule '{dotted_key}'")
    return node


def rules_block(name: str) -> dict[str, Any]:
    """Return a rules block without its metadata keys."""
    body = load_rules()[name]
    return {k: v for k, v in body.items() if k not in META_KEYS}


@dataclass(frozen=True)
class Settings:
    database_url: str
    llm_provider: str
    llm_model: str
    anthropic_api_key_present: bool

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider == "anthropic" and self.anthropic_api_key_present


def _secret(name: str) -> str | None:
    """Env var first; then Streamlit secrets if running under Streamlit (deployed)."""
    val = os.environ.get(name)
    if val:
        return val
    try:  # optional, never required
        import streamlit as st  # noqa: PLC0415

        return st.secrets.get(name)  # type: ignore[no-any-return]
    except Exception:
        return None


def get_settings() -> Settings:
    db_url = _secret("DATABASE_URL") or f"sqlite:///{(DATA_DIR / 'opspilot.db').as_posix()}"
    provider = (_secret("LLM_PROVIDER") or "none").strip().lower()
    if provider not in ("none", "anthropic"):
        provider = "none"
    return Settings(
        database_url=db_url,
        llm_provider=provider,
        llm_model=_secret("LLM_MODEL") or "claude-sonnet-5-5",
        anthropic_api_key_present=bool(_secret("ANTHROPIC_API_KEY")),
    )
