"""Registry of module checks used by the daily job.

Each module (M1-M10) registers a `ModuleJob` with:
  - check(session, date) -> list[AlertIn]   (pure rule logic over the day's data)
  - brief(session, date) -> list[str]        (optional lines for the Daily Ops Brief)
Phase 0 ships the framework only; modules are added from Phase 1 onwards.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from opspilot.core.schemas import AlertIn

CheckFn = Callable[[Session, date], list[AlertIn]]
BriefFn = Callable[[Session, date], list[dict]]


@dataclass(frozen=True)
class ModuleJob:
    code: str
    check: CheckFn
    brief: BriefFn | None = None


_JOBS: dict[str, ModuleJob] = {}

# Python modules that call `register(...)` at import time. Filled in as phases land.
MODULE_PATHS: list[str] = [
    "opspilot.modules.kyc",  # M1 (Phase 4)
    "opspilot.modules.rms",  # M2 (Phase 2)
    "opspilot.modules.mf_sip",  # M3 (Phase 1)
    "opspilot.modules.ipo",  # M4 (Phase 1)
    "opspilot.modules.research",  # M5 (Phase 4)
    "opspilot.modules.support",  # M6 (Phase 3)
    "opspilot.modules.back_office",  # M7 (Phase 2)
    "opspilot.modules.partners",  # M8 (Phase 4)
    "opspilot.modules.compliance",  # M9 (Phase 3)
    "opspilot.modules.renewals",  # M10 (Phase 4)
]


def register(job: ModuleJob) -> None:
    _JOBS[job.code] = job


def modules() -> list[ModuleJob]:
    return [_JOBS[k] for k in sorted(_JOBS, key=lambda c: (len(c), c))]


def load_modules() -> None:
    for path in MODULE_PATHS:
        importlib.import_module(path)
