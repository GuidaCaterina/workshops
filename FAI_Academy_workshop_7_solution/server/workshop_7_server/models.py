"""Public API contracts. These describe records, not agent decisions."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Service = Literal["repairs", "waste"]
Area = Literal["North Valley", "Central", "East Ridge"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Case(Record):
    reference: str
    service: Service
    address_id: str
    address: str
    area: Area
    status: Literal["open", "awaiting_work", "closed"]
    summary: str
    reported_on: date
    event_date: date


class Visit(Record):
    id: str
    scheduled_for: datetime
    status: Literal["scheduled", "cancelled", "completed"]
    completed_at: datetime | None
    outcome: Literal["inspection_only", "repair_completed"] | None
    note: str


class Visits(Record):
    visits: list[Visit]
    replacement_visit: datetime | None


class Collection(Record):
    id: str
    address_id: str
    date: date
    stream: Literal["recycling", "general_waste"]
    status: Literal["completed", "not_completed"]
    note: str


class Notice(Record):
    id: str
    service: Service
    area: Area
    valid_from: date
    valid_to: date
    summary: str
    recovery_date: date | None
    recovery_confirmed: bool


class Rules(Record):
    service: Service
    version: str
    rules: list[str]


class Dataset(Record):
    as_of: datetime
    cases: list[Case]
    visits: dict[str, Visits]
    collections: list[Collection]
    notices: list[Notice]
    rules: dict[Service, Rules]


class Result[T](Record):
    status: Literal["ok"] = "ok"
    as_of: datetime
    source: str
    data: T


class CaseList(Record):
    cases: list[Case]


class CollectionList(Record):
    records: list[Collection]


class NoticeList(Record):
    notices: list[Notice]


class APIError(Record):
    status: str
    message: str
    retryable: bool = False


class NoQuery(Record):
    pass


class CasesQuery(Record):
    service: Service | None = None


class CollectionsQuery(Record):
    address_id: str = Field(pattern=r"^ADR-[0-9]{3}$")
    date: date


class NoticesQuery(Record):
    service: Service
    area: Area
    date: date
