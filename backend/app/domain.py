from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
START = datetime(2026, 12, 19, 12, 45, tzinfo=IST)
ORDER = "BOL-104"
ITEMS = {"biryani": 25000, "starter": 18000, "lime_soda": 5000}
TOTAL = sum(ITEMS.values())
STALE_MINUTES = 10
QUOTE_SECONDS = 120
SAFETY_MINUTES = 2
HANDOFF_MINUTES = 2
MATERIAL_MINUTES = 3


class Role(StrEnum):
    CUSTOMER = "customer"
    RESTAURANT = "restaurant"
    RIDER = "rider"


class Choice(StrEnum):
    KEEP_FULL = "KEEP_FULL"
    OMIT_STARTER = "OMIT_STARTER"
    CANCEL_ALL = "CANCEL_ALL"


class State(StrEnum):
    GATHERING = "GATHERING"
    OFFERED = "OFFERED"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CHECKING = "CHECKING"
    CLARIFICATION = "CLARIFICATION"
    REVIEW = "REVIEW"
    RESOLVED = "RESOLVED"


class Pickup(StrEnum):
    NOT_COLLECTED = "NOT_COLLECTED"
    COLLECTED = "COLLECTED"
    UNKNOWN = "UNKNOWN"
    DISPUTED = "DISPUTED"


def at(minute: int) -> datetime:
    return START + timedelta(minutes=minute)


def clock(minute: int | None) -> str | None:
    return None if minute is None else at(minute).strftime("%I:%M %p").lstrip("0")


def money(paise: int) -> str:
    rupees, fraction = divmod(paise, 100)
    return f"₹{rupees:,}" + (f".{fraction:02d}" if fraction else "")


def item_name(item: str) -> str:
    return item.replace("_", " ")


@dataclass(frozen=True)
class Fact:
    id: int
    value: object
    minute: int
    source: str
    role: str
    field: str


Facts = dict[tuple[str, str], Fact]


@dataclass(frozen=True)
class Assessment:
    deadline: int | None
    confirmed: bool
    full_eta: int | None
    partial_eta: int | None
    pickup: Pickup
    choices: tuple[Choice, ...]
    missing: tuple[str, ...]
    reason: str
    signature: dict
    evidence: tuple[int, ...]

    @property
    def cutoff(self) -> int | None:
        return None if self.deadline is None else self.deadline - SAFETY_MINUTES

    def on_time(self, eta: int | None) -> bool:
        return self.confirmed and eta is not None and self.cutoff is not None and eta <= self.cutoff

    def snapshot(self) -> dict:
        return {
            "deadline": self.deadline, "full_eta": self.full_eta, "partial_eta": self.partial_eta,
            "full_on_time": self.on_time(self.full_eta), "partial_on_time": self.on_time(self.partial_eta),
            "choices": list(self.choices), "signature": self.signature, "evidence": list(self.evidence),
            "options": [option(choice, self) for choice in self.choices],
        }


def money_split(choice: Choice) -> tuple[int, int]:
    refunds = {Choice.KEEP_FULL: 0, Choice.OMIT_STARTER: ITEMS["starter"], Choice.CANCEL_ALL: TOTAL}
    refund = refunds[choice]
    return refund, TOTAL - refund


def option(choice: Choice, a: Assessment) -> dict:
    refund, retained = money_split(choice)
    removed = {
        Choice.KEEP_FULL: [], Choice.OMIT_STARTER: ["starter"], Choice.CANCEL_ALL: list(ITEMS),
    }[choice]
    eta = {Choice.KEEP_FULL: a.full_eta, Choice.OMIT_STARTER: a.partial_eta, Choice.CANCEL_ALL: None}[choice]
    label = {
        Choice.KEEP_FULL: "Keep full order",
        Choice.OMIT_STARTER: "Send without starter",
        Choice.CANCEL_ALL: "Cancel full order",
    }[choice]
    arrival = f"estimated arrival {clock(eta)}" if eta is not None else "no delivery"
    items = ", ".join(map(item_name, removed)) if removed else "all items kept"
    readback = f"{label}, {items + ' removed' if removed else items}, {arrival}, {refund // 100} rupees simulated refund."
    return {
        "choice": choice, "label": label, "removed": removed,
        "kept": [item for item in ITEMS if item not in removed],
        "eta": eta, "eta_label": clock(eta), "refund_paise": refund,
        "refund_label": money(refund), "retained_paise": retained,
        "retained_label": money(retained), "readback": readback,
    }


def assess(facts: Facts, now: int, *, platform_delayed: bool, immediate: bool = False) -> Assessment:
    def get(role: Role, field: str, default=None):
        fact = facts.get((role, field))
        return default if fact is None else fact.value

    def fresh(role: Role, field: str):
        fact = facts.get((role, field))
        return fact.value if fact is not None and now - fact.minute <= STALE_MINUTES else None

    reports = {
        value for role in (Role.RESTAURANT, Role.RIDER)
        if (value := get(role, "pickup")) in (Pickup.COLLECTED, Pickup.NOT_COLLECTED)
    }
    fixture_pickup = get("operator", "pickup", Pickup.NOT_COLLECTED)
    pickup = Pickup.DISPUTED if len(reports) > 1 else Pickup(next(iter(reports), fixture_pickup))
    unreachable = get(Role.RESTAURANT, "unreachable", False)
    safe = get(Role.RIDER, "safe")
    full = None if unreachable else fresh(Role.RESTAURANT, "full_wait")
    partial = None if unreachable else fresh(Role.RESTAURANT, "partial_wait")
    arrival = fresh(Role.RIDER, "arrival_wait") if safe else None
    travel = fresh(Role.RIDER, "travel_minutes") if safe else None
    removable = fresh(Role.RESTAURANT, "removable")
    packed = fresh(Role.RESTAURANT, "packed")
    deadline = get(Role.CUSTOMER, "deadline")
    confirmed = get(Role.CUSTOMER, "deadline_confirmed", False)
    must = get(Role.CUSTOMER, "must_have", [])
    allowed = get(Role.CUSTOMER, "allow_omit", [])
    no_sub = get(Role.CUSTOMER, "no_substitution")
    cutoff = deadline - SAFETY_MINUTES if confirmed and deadline is not None else None

    def eta(ready):
        return max(now, ready, arrival) + HANDOFF_MINUTES + travel if None not in (ready, arrival, travel) else None

    full_eta, partial_eta = eta(full), eta(partial)
    full_on = cutoff is not None and full_eta is not None and full_eta <= cutoff
    partial_on = cutoff is not None and partial_eta is not None and partial_eta <= cutoff
    partial_allowed = bool(removable and "starter" in allowed and "starter" not in must
                           and packed is not None and {"biryani", "lime_soda"}.issubset(packed))
    missing = tuple(field for field, value in {
        "confirmed_deadline": cutoff, "full_wait": full, "partial_wait": partial,
        "removable": removable, "packed": packed, "rider_safe": safe,
        "arrival_wait": arrival, "travel_minutes": travel,
    }.items() if value is None)
    choices: tuple[Choice, ...] = ()
    if pickup == Pickup.DISPUTED:
        reason = "PICKUP_DISPUTED"
    elif pickup == Pickup.COLLECTED:
        reason = "ALREADY_COLLECTED"
    elif unreachable:
        reason = "KITCHEN_UNREACHABLE"
        if platform_delayed and get(Role.RIDER, "pickup") == Pickup.NOT_COLLECTED:
            choices = (Choice.CANCEL_ALL,)
    elif full_on:
        reason = "ON_TIME_CANCEL_REVIEW" if immediate else "FULL_ON_TIME"
        if not immediate:
            choices = (Choice.KEEP_FULL,)
    elif immediate and platform_delayed:
        reason, choices = "PLATFORM_DELAY", (Choice.CANCEL_ALL,)
    elif cutoff is not None and full_eta is not None:
        reason, choices = "FULL_LATE", (Choice.CANCEL_ALL,)
        if not immediate and partial_allowed and partial_on:
            choices = (Choice.OMIT_STARTER, Choice.CANCEL_ALL)
    else:
        reason = "MISSING_EVIDENCE"
    signature = {
        "deadline": deadline, "confirmed": confirmed, "pickup": pickup, "must": must,
        "allowed": allowed, "no_sub": no_sub, "packed": packed, "removable": removable,
        "missing": missing, "unreachable": unreachable, "platform_delayed": platform_delayed,
    }
    return Assessment(deadline, confirmed, full_eta, partial_eta, pickup, choices, missing, reason,
                      signature, tuple(sorted(fact.id for fact in facts.values())))


def material_change(old: dict, current: Assessment) -> str | None:
    new = current.snapshot()
    if current.pickup == Pickup.DISPUTED:
        return "PICKUP_DISPUTED"
    if old["signature"]["pickup"] != new["signature"]["pickup"]:
        return "PICKUP_CHANGED"
    if old["signature"]["deadline"] != current.deadline or old["signature"]["confirmed"] != current.confirmed:
        return "DEADLINE_CHANGED"
    if old["signature"] != {**new["signature"], "missing": list(current.missing)}:
        return "EVIDENCE_CHANGED"
    for basket in ("full", "partial"):
        before, after = old[f"{basket}_eta"], new[f"{basket}_eta"]
        if old[f"{basket}_on_time"] != new[f"{basket}_on_time"]:
            return "ETA_CROSSED_CUTOFF"
        if (before is None) != (after is None):
            return "EVIDENCE_CHANGED"
        if before is not None and after is not None and abs(before - after) >= MATERIAL_MINUTES:
            return "ETA_CHANGED"
    if old["choices"] != new["choices"]:
        return "ELIGIBILITY_CHANGED"
    splits = lambda snapshot: [(o["choice"], o["refund_paise"], o["retained_paise"]) for o in snapshot["options"]]
    if splits(old) != splits(new):
        return "AMOUNT_CHANGED"
    return None
