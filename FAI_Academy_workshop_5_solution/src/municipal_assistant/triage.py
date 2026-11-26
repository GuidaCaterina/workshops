"""Workshop 4 contracts and deterministic request transitions."""

import re
from datetime import date
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

SCHEMA_VERSION = "request-v1"

Category = Literal[
    "certificates",
    "residence",
    "parking",
    "fees",
    "appointments",
    "complaints",
    "other",
    "unknown",
]
Action = Literal["ask", "answer", "handoff", "emergency"]
Status = Literal["needs_information", "ready", "unsupported", "blocked", "urgent"]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, allow_inf_nan=False
    )


class ArgumentSpec(Contract):
    name: str = Field(min_length=1)
    question: str | None = Field(default=None, min_length=1)


class CategorySpec(Contract):
    name: Category
    required: tuple[ArgumentSpec, ...]
    optional: tuple[ArgumentSpec, ...]


# Required argument order is the clarification priority. These are fictional conventions.
CATEGORIES = {
    category.name: category
    for category in (
        CategorySpec(
            name="certificates",
            required=(
                ArgumentSpec(
                    name="certificate_type",
                    question="Which type of certificate do you need?",
                ),
                ArgumentSpec(
                    name="requested_action",
                    question="What would you like to do with the certificate?",
                ),
                ArgumentSpec(
                    name="person_concerned",
                    question="What is the full name of the person the certificate is for?",
                ),
            ),
            optional=(
                ArgumentSpec(name="intended_use"),
                ArgumentSpec(name="needed_by"),
            ),
        ),
        CategorySpec(
            name="residence",
            required=(
                ArgumentSpec(
                    name="requested_action",
                    question="What residence or address change do you need help with?",
                ),
                ArgumentSpec(
                    name="affected_address",
                    question="Which address does this request concern?",
                ),
                ArgumentSpec(
                    name="effective_date",
                    question="When does the address change take effect?",
                ),
            ),
            optional=(
                ArgumentSpec(name="previous_address"),
                ArgumentSpec(name="existing_reference"),
            ),
        ),
        CategorySpec(
            name="parking",
            required=(
                ArgumentSpec(
                    name="requested_action",
                    question="What would you like to do with the parking permit?",
                ),
                ArgumentSpec(
                    name="parking_area",
                    question="Which parking area or address does the permit concern?",
                ),
                ArgumentSpec(
                    name="vehicle_registration",
                    question="What is the vehicle registration?",
                ),
            ),
            optional=(
                ArgumentSpec(name="existing_reference"),
                ArgumentSpec(name="expiry_date"),
            ),
        ),
        CategorySpec(
            name="fees",
            required=(
                ArgumentSpec(
                    name="service",
                    question="Which municipal fee or service does this concern?",
                ),
                ArgumentSpec(name="issue", question="What is the issue with the fee?"),
                ArgumentSpec(
                    name="requested_help",
                    question="What help would you like with this fee?",
                ),
            ),
            optional=(
                ArgumentSpec(name="notice_reference"),
                ArgumentSpec(name="amount"),
            ),
        ),
        CategorySpec(
            name="appointments",
            required=(
                ArgumentSpec(
                    name="service", question="Which service is the appointment for?"
                ),
                ArgumentSpec(
                    name="requested_action",
                    question="Would you like to book, change, or cancel an appointment?",
                ),
                ArgumentSpec(
                    name="appointment_time",
                    question="What is the preferred date and time, or the existing appointment date and time if changing or cancelling?",
                ),
            ),
            optional=(
                ArgumentSpec(name="booking_reference"),
                ArgumentSpec(name="accessibility_needs"),
            ),
        ),
        CategorySpec(
            name="complaints",
            required=(
                ArgumentSpec(
                    name="problem_type",
                    question="Which service or type of problem does this concern?",
                ),
                ArgumentSpec(name="location", question="Where is the problem?"),
                ArgumentSpec(
                    name="description",
                    question="Please describe the problem you want to report.",
                ),
            ),
            optional=(
                ArgumentSpec(name="first_noticed"),
                ArgumentSpec(name="existing_reference"),
            ),
        ),
    )
}
REQUIRED = {
    name: tuple((arg.name, arg.question) for arg in category.required)
    for name, category in CATEGORIES.items()
}
OPTIONAL = {
    name: tuple(arg.name for arg in category.optional)
    for name, category in CATEGORIES.items()
}
# Only closed, known equivalents are canonicalized. Free-text facts stay verbatim.
CANONICAL_DETAIL_ALIASES: dict[str, dict[str, dict[str, str]]] = {
    "certificates": {
        "certificate_type": {
            "birth certificate": "birth",
            "birth_certificate": "birth",
            "marriage certificate": "marriage",
            "marriage_certificate": "marriage",
        },
        "requested_action": {"request a new copy": "request"},
    },
    "residence": {
        "requested_action": {
            "register my move": "register move",
            "register_move": "register move",
            "registrare il trasloco": "register move",
        },
    },
    "fees": {
        "service": {
            "waste collection fee": "waste collection",
            "waste collection charge": "waste collection",
        },
    },
    "appointments": {
        "requested_action": {
            "book appointment": "book",
            "cancel appointment": "cancel",
        },
    },
    "complaints": {
        "problem_type": {
            "streetlight outage": "streetlight",
            "streetlight not lighting": "streetlight",
            "streetlight does not light": "streetlight",
            "live wire sparking": "electrical hazard",
        },
    },
}


def canonical_detail_value(category: str, field: str, value: str | None) -> str | None:
    if value is None:
        return None
    aliases = CANONICAL_DETAIL_ALIASES.get(category, {}).get(field, {})
    key = value.strip().casefold()
    if key in aliases:
        return aliases[key]
    for canonical in aliases.values():
        if key == canonical.casefold():
            return canonical
    return value


class GeneralFields(Contract):
    person_name: str | None
    reference_number: str | None
    amount: int | float | None
    date: str | None


class FieldDelta(Contract):
    """Only explicitly present keys change accepted general fields."""

    person_name: str | None = None
    reference_number: str | None = None
    amount: int | float | None = None
    date: str | None = None


def empty_fields() -> GeneralFields:
    return GeneralFields(
        person_name=None, reference_number=None, amount=None, date=None
    )


def detail_names(category: str) -> list[str]:
    return [name for name, _ in REQUIRED.get(category, ())] + list(
        OPTIONAL.get(category, ())
    )


DATE_DETAILS = frozenset(
    {"needed_by", "effective_date", "expiry_date", "appointment_time", "first_noticed"}
)
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("january", "gennaio"), ("february", "febbraio"),
            ("march", "marzo"), ("april", "aprile"),
            ("may", "maggio"), ("june", "giugno"),
            ("july", "luglio"), ("august", "agosto"),
            ("september", "settembre"), ("october", "ottobre"),
            ("november", "novembre"), ("december", "dicembre"),
        ),
        start=1,
    )
    for name in names
}
_NAMED_DATE = re.compile(
    r"\b(?P<day>\d{1,2})\s+(?P<month>[A-Za-z]+)\s+(?P<year>\d{4})\b",
    re.IGNORECASE,
)
_MONTH_FIRST_DATE = re.compile(
    r"\b(?P<month>[A-Za-z]+)\s+(?P<day>\d{1,2}),?\s+(?P<year>\d{4})\b",
    re.IGNORECASE,
)
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def has_exact_date(value: str) -> bool:
    """Require a real calendar day with an explicit month and year."""
    for match in _ISO_DATE.finditer(value):
        try:
            date.fromisoformat(match.group())
            return True
        except ValueError:
            pass
    for pattern in (_NAMED_DATE, _MONTH_FIRST_DATE):
        for match in pattern.finditer(value):
            month = _MONTHS.get(match["month"].casefold())
            if month is not None:
                try:
                    date(int(match["year"]), month, int(match["day"]))
                    return True
                except ValueError:
                    pass
    return False


class ExtractionFields(Contract):
    enquiry_kind: Literal["general", "specific"]
    evidence: str = Field(min_length=1, max_length=500)
    unavailable_details: list[str]
    ambiguities: list[str]
    fields: FieldDelta
    urgency_level: Literal["routine", "time_sensitive", "urgent"]
    urgency_rationale: str = Field(min_length=1, max_length=500)


def category_extraction_model(category: Category):
    detail_fields: dict[str, Any] = {
        name: (str | None, None) for name in detail_names(category)
    }
    details_model = create_model(
        f"{category.title()}Details",
        __base__=Contract,
        **detail_fields,
    )
    return create_model(
        f"{category.title()}Extraction",
        __base__=ExtractionFields,
        details=(details_model, ...),
    )


class Extraction(Contract):
    """A delta: omitted keys preserve facts; explicit null values clear them."""

    transition: Literal["continue", "new"]
    category: Category
    enquiry_kind: Literal["general", "specific"]
    evidence: str = Field(min_length=1, max_length=500)
    details: dict[str, str | None]
    unavailable_details: list[str]
    ambiguities: list[str]
    fields: FieldDelta
    urgency_level: Literal["routine", "time_sensitive", "urgent"]
    urgency_rationale: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        allowed = set(detail_names(self.category))
        if set(self.details) - allowed:
            raise ValueError("details contain fields outside the selected category")
        if set(self.unavailable_details) - allowed:
            raise ValueError("unavailable_details must name category fields")
        allowed_ambiguities = allowed | {"category", "request"}
        invalid_ambiguities = sorted(set(self.ambiguities) - allowed_ambiguities)
        if invalid_ambiguities:
            raise ValueError(
                f"Invalid ambiguities {invalid_ambiguities}; "
                f"allowed for {self.category}: {sorted(allowed_ambiguities)}"
            )
        for name in self.unavailable_details:
            if self.details.get(name) is not None:
                raise ValueError(f"{name} cannot have a value and be unavailable")
        if any(
            value is not None and not value.strip() for value in self.details.values()
        ):
            raise ValueError("unknown details must be null, not empty strings")
        for name in DATE_DETAILS.intersection(self.details):
            value = self.details[name]
            if value is not None and not has_exact_date(value):
                raise ValueError(f"{name} requires an exact calendar day, month, and year")
        if self.fields.date is not None and not has_exact_date(self.fields.date):
            raise ValueError("fields.date requires an exact calendar day, month, and year")
        return self


def decision(
    category: str,
    kind: str,
    details: dict[str, str | None],
    unavailable: list[str],
    ambiguities: list[str],
    urgency: str,
) -> tuple[list[str], Status, Action]:
    missing = (
        [name for name, _ in REQUIRED.get(category, ()) if not details.get(name)]
        if kind == "specific"
        else []
    )
    if urgency == "urgent":
        return missing, "urgent", "emergency"
    if set(ambiguities) & {"request", "category"} or category == "unknown":
        return missing, "needs_information", "ask"
    if category == "other":
        return missing, "unsupported", "handoff"
    if set(missing) & set(unavailable):
        return missing, "blocked", "handoff"
    if missing or ambiguities:
        return missing, "needs_information", "ask"
    return missing, "ready", "answer"


class RequestRecord(Contract):
    schema_version: Literal["request-v1"] = "request-v1"
    conversation_id: str
    active_request_id: str
    request_number: int = Field(ge=1)
    turn_number: int = Field(ge=1)
    category: Category
    enquiry_kind: Literal["general", "specific"]
    evidence: str
    details: dict[str, str | None]
    unavailable_details: list[str]
    ambiguities: list[str]
    missing_fields: list[str]
    initial_missing_fields: list[str] = Field(default_factory=list)
    status: Status
    next_action: Action
    clarification_count: int = Field(ge=0)
    fields: GeneralFields
    urgency_level: Literal["routine", "time_sensitive", "urgent"]
    urgency_rationale: str

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if set(self.details) != set(detail_names(self.category)):
            raise ValueError("record must contain exactly the category's detail fields")
        if set(self.unavailable_details) - set(self.details):
            raise ValueError("unknown unavailable detail")
        if set(self.ambiguities) - set(self.details) - {"category", "request"}:
            raise ValueError("unknown ambiguity")
        if any(self.details[name] is not None for name in self.unavailable_details):
            raise ValueError("unavailable details cannot contain values")
        expected = decision(
            self.category,
            self.enquiry_kind,
            self.details,
            self.unavailable_details,
            self.ambiguities,
            self.urgency_level,
        )
        if (self.missing_fields, self.status, self.next_action) != expected:
            raise ValueError("inconsistent missing fields, status, or next action")
        required = {name for name, _ in REQUIRED.get(self.category, ())}
        if set(self.initial_missing_fields) - required:
            raise ValueError("initial missing fields must belong to the category")
        if (
            self.active_request_id
            != f"{self.conversation_id}:request-{self.request_number}"
        ):
            raise ValueError(
                "active request identifier does not match its conversation"
            )
        return self


class ConversationState(Contract):
    """Durable conversation cursor, including a deliberately closed request."""

    schema_version: Literal["conversation-v1"] = "conversation-v1"
    conversation_id: str
    turn_number: int = Field(ge=0)
    request_number: int = Field(ge=0)
    active_request: RequestRecord | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.active_request is not None and (
            self.active_request.conversation_id != self.conversation_id
            or self.active_request.turn_number != self.turn_number
            or self.active_request.request_number != self.request_number
        ):
            raise ValueError("active request does not match conversation cursor")
        return self


def state_from_input(
    prior_state: ConversationState | RequestRecord | dict[str, Any] | None,
    conversation_id: str,
) -> ConversationState:
    """Normalize saved state or a legacy record without mutating the input."""
    if prior_state is None:
        return ConversationState(
            conversation_id=conversation_id, turn_number=0, request_number=0
        )
    if isinstance(prior_state, ConversationState):
        return prior_state.model_copy(deep=True)
    if isinstance(prior_state, RequestRecord):
        record = prior_state.model_copy(deep=True)
    elif prior_state.get("schema_version") == "conversation-v1":
        return ConversationState.model_validate(prior_state)
    else:
        record = RequestRecord.model_validate(prior_state)
    return ConversationState(
        conversation_id=record.conversation_id,
        turn_number=record.turn_number,
        request_number=record.request_number,
        active_request=record,
    )


def clarify_active(prior: RequestRecord | None, turn_number: int) -> RequestRecord | None:
    """Preserve accepted facts while asking which request to handle."""
    if prior is None:
        return None
    data = prior.model_dump()
    data.update(turn_number=turn_number, ambiguities=["request"])
    missing, status, next_action = decision(
        data["category"],
        data["enquiry_kind"],
        data["details"],
        data["unavailable_details"],
        data["ambiguities"],
        data["urgency_level"],
    )
    data.update(
        missing_fields=missing,
        status=status,
        next_action=next_action,
        clarification_count=prior.clarification_count + 1,
    )
    return RequestRecord.model_validate(data)


def update_record(
    proposal: Extraction,
    prior: RequestRecord | None,
    conversation_id: str,
    turn_number: int,
    *,
    previous_request_number: int = 0,
) -> RequestRecord:
    """Merge validated deltas without mutating the supplied record."""
    if prior and (
        prior.conversation_id != conversation_id or turn_number <= prior.turn_number
    ):
        raise ValueError(
            "conversation identity or turn order does not match prior state"
        )
    if (
        prior
        and proposal.transition == "continue"
        and prior.category not in ("unknown", proposal.category)
    ):
        raise ValueError("changing category requires a new request")
    fresh = prior is None or proposal.transition == "new"
    number = (
        (prior.request_number + 1 if prior else previous_request_number + 1)
        if fresh
        else prior.request_number
    )
    same_category = (
        prior is not None and not fresh and prior.category == proposal.category
    )
    details = (
        dict(prior.details)
        if same_category
        else dict.fromkeys(detail_names(proposal.category))
    )
    fields = empty_fields().model_dump() if fresh else prior.fields.model_dump()
    unavailable = set(prior.unavailable_details) if same_category else set()
    for name, value in proposal.details.items():
        details[name] = canonical_detail_value(proposal.category, name, value)
        unavailable.discard(name)
    for name, value in proposal.fields.model_dump(exclude_unset=True).items():
        fields[name] = value
    for name in proposal.unavailable_details:
        details[name] = None
        unavailable.add(name)
    data: dict[str, Any] = {
        "conversation_id": conversation_id,
        "active_request_id": f"{conversation_id}:request-{number}",
        "request_number": number,
        "turn_number": turn_number,
        "category": proposal.category,
        "enquiry_kind": proposal.enquiry_kind,
        "evidence": proposal.evidence,
        "details": details,
        "initial_missing_fields": (
            list(prior.initial_missing_fields) if same_category else []
        ),
        "fields": fields,
        "unavailable_details": sorted(unavailable),
        "ambiguities": proposal.ambiguities,
        "clarification_count": 0 if fresh else prior.clarification_count,
        "urgency_level": proposal.urgency_level,
        "urgency_rationale": proposal.urgency_rationale,
    }
    required = {name for name, _ in REQUIRED.get(data["category"], ())}
    if required.intersection(data["ambiguities"]):
        data["enquiry_kind"] = "specific"
    missing, status, action = decision(
        data["category"],
        data["enquiry_kind"],
        data["details"],
        data["unavailable_details"],
        data["ambiguities"],
        data["urgency_level"],
    )
    data.update(missing_fields=missing, status=status, next_action=action)
    if prior is None or proposal.transition == "new" or (
        prior.category == "unknown" and proposal.category != "unknown"
    ):
        data["initial_missing_fields"] = list(missing)
    data["clarification_count"] += int(action == "ask")
    return RequestRecord.model_validate(data)


def deterministic_answer(record: RequestRecord) -> str | None:
    if record.next_action == "emergency":
        return "For an immediate danger, contact local emergency services now. Do not wait to complete this intake."
    if record.next_action == "handoff":
        return "I cannot complete this intake with the available information. Please contact the official front desk for help; I have not submitted or approved anything."
    if record.next_action == "answer":
        return None
    if "request" in record.ambiguities:
        return "Which request would you like us to handle first?"
    if record.category == "unknown" or "category" in record.ambiguities:
        return "What municipal service or request would you like help with?"
    if record.ambiguities:
        field = record.ambiguities[0]
        return f"Could you clarify the {field.replace('_', ' ')} for this request?"
    return dict(REQUIRED[record.category])[record.missing_fields[0]]
