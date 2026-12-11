"""Shared response shapes. Step 5 S4: "A normal read of a blocked forecast can return its
explicit business state and null value; a transport/service failure remains a service
error." ErrorEnvelope is for the latter; a blocked business state is represented in each
resource's own schema (e.g. ForecastRunOut.validity == "blocked"), never as an HTTP error.
"""
from __future__ import annotations

from pydantic import BaseModel


class ErrorEnvelope(BaseModel):
    error: str
    detail: str
    evidence_id: str | None = None


class Page(BaseModel):
    limit: int
    offset: int
    total: int
