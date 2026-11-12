from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Status = Literal["reviewing", "casual", "es", "interviewing", "offered", "accepted", "declined", "closed"]
EventType = Literal["message", "casual", "interview", "test", "offer", "note", "status"]

STATUS_LABELS = {
    "reviewing": "考虑中",
    "casual": "说明会/面谈",
    "es": "ES提出",
    "interviewing": "选考中",
    "offered": "内定",
    "accepted": "已接受",
    "declined": "已拒绝",
    "closed": "已结束",
}
ACTIVE_STATUSES = ("reviewing", "casual", "es", "interviewing", "offered")
# status only moves forward along FLOW (skipping is fine); accepted / declined / closed end it from any open state
STATUS_FLOW = ("reviewing", "casual", "es", "interviewing", "offered")
FINAL_STATUSES = ("accepted", "declined", "closed")


def can_move(current: str, new: str) -> bool:
    if new == current:
        return True
    if current in FINAL_STATUSES:
        return False
    if new in FINAL_STATUSES:
        return True
    return STATUS_FLOW.index(new) > STATUS_FLOW.index(current)


class OfferIn(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    position: str = ""
    source: str = "其他"
    source_url: str = ""
    status: Status = "reviewing"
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
            raise ValueError("errors.salary_range")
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


EsStatus = Literal["draft", "submitted", "passed", "failed"]


EsKind = Literal["section", "text", "textarea", "choice", "multi"]


class EsQuestionIn(BaseModel):
    id: int | None = None  # existing question: keeps its saved answers; omitted = new question
    kind: EsKind = "textarea"  # section = heading only; choice = pick one; multi = pick several
    group: str = Field("", max_length=300)  # fields with the same group sit under one heading
    question: str = Field("", max_length=500)
    options: list[str] = Field(default_factory=list, max_length=30)


class EntrySheetIn(BaseModel):
    """Title plus the question list shared by every version of the sheet (built-in questions come with it)."""
    title: str = Field(min_length=1, max_length=200)
    questions: list[EsQuestionIn] = Field(default_factory=list, max_length=80)


class EsVersionIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    offer_id: int | None = None
    status: EsStatus = "draft"
    deadline: date | None = None
    copy_from: int | None = None  # version whose current answers seed the new one


class EsVersionPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    offer_id: int | None = None  # sent as null = unlink
    status: EsStatus | None = None
    deadline: date | None = None


class EsCardIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["education", "pr", "research", "motivation", "skills", "custom"] = "education"  # only used when creating


class EsCardOrder(BaseModel):
    ids: list[int] = Field(max_length=100)  # card ids in the wanted order


class EsAnswerIn(BaseModel):
    text: str = Field("", max_length=20000)


class EventIn(BaseModel):
    type: EventType = "note"
    title: str = Field(min_length=1, max_length=300)
    happened_at: datetime
    note: str = ""
