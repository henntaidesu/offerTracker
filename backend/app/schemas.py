from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Status = Literal["new", "reviewing", "casual", "interviewing", "offered", "accepted", "declined", "closed"]
EventType = Literal["message", "casual", "interview", "test", "offer", "note", "status"]

STATUS_LABELS = {
    "new": "新收到",
    "reviewing": "考虑中",
    "casual": "面谈",
    "interviewing": "选考中",
    "offered": "内定",
    "accepted": "已接受",
    "declined": "已拒绝",
    "closed": "已结束",
}
ACTIVE_STATUSES = ("new", "reviewing", "casual", "interviewing", "offered")
# status only moves forward along FLOW (skipping is fine); declined / closed end it from any open state
STATUS_FLOW = ("new", "reviewing", "casual", "interviewing", "offered", "accepted")
FINAL_STATUSES = ("accepted", "declined", "closed")


def can_move(current: str, new: str) -> bool:
    if new == current:
        return True
    if current in FINAL_STATUSES:
        return False
    if new in ("declined", "closed"):
        return True
    return STATUS_FLOW.index(new) > STATUS_FLOW.index(current)


class OfferIn(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    position: str = ""
    source: str = "其他"
    source_url: str = ""
    status: Status = "new"
    salary_min: int | None = Field(None, ge=0)
    salary_max: int | None = Field(None, ge=0)
    location: str = ""
    work_style: str = ""
    contact: str = ""
    received_at: date | None = None
    deadline: date | None = None
    next_action: str = ""
    next_action_at: date | None = None
    rating: int = Field(0, ge=0, le=5)
    favorite: bool = False
    tags: str = ""
    notes: str = ""

    @model_validator(mode="after")
    def check_salary(self):
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("最低月收不能高于最高月收")
        return self


class OfferPatch(BaseModel):
    """Partial update; only fields that are sent get written."""
    company: str | None = Field(None, min_length=1, max_length=200)
    position: str | None = None
    source: str | None = None
    source_url: str | None = None
    status: Status | None = None
    salary_min: int | None = Field(None, ge=0)
    salary_max: int | None = Field(None, ge=0)
    location: str | None = None
    work_style: str | None = None
    contact: str | None = None
    received_at: date | None = None
    deadline: date | None = None
    next_action: str | None = None
    next_action_at: date | None = None
    rating: int | None = Field(None, ge=0, le=5)
    favorite: bool | None = None
    tags: str | None = None
    notes: str | None = None


Degree = Literal["bachelor", "master", "doctor"]
class SettingsPatch(BaseModel):
    degree: Degree | None = None
    deepseek_model: str | None = Field(None, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")  # any id from GET /models
    deepseek_api_key: str | None = Field(None, max_length=300)  # '' clears it; never echoed back


class EventIn(BaseModel):
    type: EventType = "note"
    title: str = Field(min_length=1, max_length=300)
    happened_at: datetime
    note: str = ""
