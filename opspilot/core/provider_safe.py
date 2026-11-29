"""Optional LLM rewording helper used by modules that keep a template as the source of truth.

Returns None in template mode or on any failure; callers then use the template text.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from opspilot.core.ai import provider


def reword(session: Session, task: str, facts: dict[str, Any], template_text: str) -> str | None:
    if not provider.llm_available():
        return None
    return provider.generate(session, task, facts,
                             "Rewrite this message so it reads naturally, keeping every number, "
                             "rating word and the final disclaimer exactly as written.\n\n" + template_text)
