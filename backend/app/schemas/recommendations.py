from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class BlockedListOut(BaseModel):
    """An honestly-empty list with its reason attached, per BR-013: a structural absence
    (no retailer recruited) is never represented the same way as a genuine zero-row
    result from a populated, in-scope query."""

    items: list[Any]
    r1_blocked: bool
    reason: str
    evidence_id: str
