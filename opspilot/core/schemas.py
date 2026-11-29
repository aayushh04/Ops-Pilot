"""Pydantic models passed between rule functions, the framework and the UI."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Severity = Literal["info", "warning", "high", "critical"]
SEVERITY_ORDER = {"critical": 0, "high": 1, "warning": 2, "info": 3}


def jsonable(value: Any) -> Any:
    """Make facts JSON-safe while keeping exact values: Decimal -> str, date -> ISO."""
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [jsonable(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


class AlertIn(BaseModel):
    """What a module's daily check returns. `facts` holds every number a draft may use."""

    module: str
    alert_type: str
    severity: Severity
    entity_type: str
    entity_id: str
    client_id: str | None = None
    title: str
    facts: dict[str, Any] = Field(default_factory=dict)
    # once=True: raise at most once per (module, type, entity) on any date, e.g. one alert
    # per failed SIP debit rather than one every day the debit stays failed.
    once: bool = False

    @field_validator("facts")
    @classmethod
    def _facts_jsonable(cls, v: dict[str, Any]) -> dict[str, Any]:
        return jsonable(v)


class GroundingIssue(BaseModel):
    kind: Literal["number", "date", "time", "code"]
    text: str
    reason: str


class GroundingResult(BaseModel):
    passed: bool
    issues: list[GroundingIssue] = Field(default_factory=list)
    checked: list[str] = Field(default_factory=list)  # every token that was checked


class InjectionResult(BaseModel):
    flagged: bool
    reasons: list[str] = Field(default_factory=list)
    matches: list[str] = Field(default_factory=list)
    method: Literal["patterns", "patterns+classifier"] = "patterns"
