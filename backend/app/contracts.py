from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .domain import Choice, Role

EventId = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")]
Minute = Annotated[int, Field(strict=True, ge=0, le=180)]
Identifier = Annotated[str, StringConstraints(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]


class Tool(StrEnum):
    SAVE_FACT = "save_fact"
    GET_OPTIONS = "get_options"
    CONFIRM_CHOICE = "confirm_choice"
    REQUEST_HUMAN = "request_human"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Input(Model):
    event_id: EventId
    sequence: Annotated[int, Field(strict=True, gt=0, le=100000)] | None = None


class Save(Input):
    field: Literal[
        "bootstrap", "deadline_in_minutes", "deadline_local", "verify_deadline", "must_have",
        "allow_omit", "no_substitution", "interrupt", "full_wait", "partial_wait", "removable",
        "packed", "pickup", "unreachable", "safe", "arrival_wait", "travel_minutes",
    ]
    value: Annotated[str, StringConstraints(max_length=80)]
    correction: bool = False


class Options(Input):
    mode: Literal["present", "informational", "immediate_cancel", "readback", "receipt"]
    choice: Choice | None = None
    offer_id: Identifier | None = None


class Confirm(Input):
    offer_id: Identifier
    choice: Choice | None = None
    intent: Literal["explicit_choice", "contextual_yes", "conditional", "hypothetical"]


class ReviewReason(StrEnum):
    CUSTOMER_REQUEST = "CUSTOMER_REQUEST"
    PICKUP_UNRESOLVED = "PICKUP_UNRESOLVED"
    ALLERGY = "ALLERGY"
    EMERGENCY = "EMERGENCY"
    BACKEND_FAILURE = "BACKEND_FAILURE"
    NOT_UNDERSTOOD = "NOT_UNDERSTOOD"
    UNSUPPORTED = "UNSUPPORTED"
    REPEATED_ABUSE = "REPEATED_ABUSE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Human(Input):
    reason: ReviewReason


INPUTS = {
    Tool.SAVE_FACT: Save,
    Tool.GET_OPTIONS: Options,
    Tool.CONFIRM_CHOICE: Confirm,
    Tool.REQUEST_HUMAN: Human,
}


class Demo(Input):
    action: Literal["reset", "advance", "seed-partners", "delay", "inject", "purge"]
    run_id: Identifier
    minutes: Literal[1, 5] = 1
    kind: Literal["collected", "conflict", "unreachable", "platform-delayed", "platform-not-delayed"] | None = None


class Login(Model):
    token: Annotated[str, StringConstraints(min_length=20, max_length=250)]


class Manual(Model):
    session: Identifier
    tool: Tool
    command: dict


class VoiceStart(Model):
    language: Literal["en", "hi"] = "en"


class VoiceEnd(Model):
    correlation: Identifier


class RoleSession(Model):
    role: Role
    fresh: bool = False
