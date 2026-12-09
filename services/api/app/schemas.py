"""Request bodies."""
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ManualTxnReq(BaseModel):
    user_id: str
    amount_usd: Decimal = Field(gt=0, le=1_000_000)
    merchant: str = Field(min_length=1, max_length=80)
    category: str | None = None
    event_date: date | None = None
    note: str | None = Field(default=None, max_length=300)


class CategoryReq(BaseModel):
    category: str


class DuplicateDecisionReq(BaseModel):
    decision: Literal["confirm", "reject"]


class AutoReq(BaseModel):
    enabled: bool


class InsightReq(BaseModel):
    user_id: str
    window_days: int = Field(default=14, ge=1, le=90)
    as_of: date | None = None


class ChatReq(BaseModel):
    user_id: str
    message: str = Field(min_length=1, max_length=500)
    source: Literal["default", "free_text"] = "free_text"
    suggestion_id: str | None = None
    params: dict = Field(default_factory=dict)
