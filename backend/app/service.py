import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from .contracts import Confirm, Demo, Human, Options, Save, Tool
from .domain import (
    Choice, Fact, ITEMS, ORDER, Pickup, QUOTE_SECONDS, Role, STALE_MINUTES, State, TOTAL,
    assess, at, clock, item_name, material_change, money, option,
)
from .logging_context import request_id
from .storage import Store, dump, load

LOG = logging.getLogger("uvicorn.error.bol.case")
CUSTOMER_FIELDS = {"deadline_in_minutes", "deadline_local", "verify_deadline", "must_have",
                   "allow_omit", "no_substitution", "interrupt"}
ROLE_FIELDS = {
    Role.CUSTOMER: CUSTOMER_FIELDS,
    Role.RESTAURANT: {"full_wait", "partial_wait", "removable", "packed", "pickup", "unreachable"},
    Role.RIDER: {"safe", "arrival_wait", "travel_minutes", "pickup"},
}
STORY_ESTIMATES = {"full_wait", "partial_wait", "removable", "packed", "arrival_wait", "travel_minutes"}
QUESTIONS = {
    "confirmed_deadline": "What time is your delivery deadline? I’ll read it back for you.",
    "full_wait": "How many minutes until the full order is ready?",
    "partial_wait": "How many minutes until the order without the starter is ready?",
    "removable": "Can the starter be removed?",
    "packed": "Which of the other items are packed?",
    "rider_safe": "Are you stopped somewhere safe?",
    "arrival_wait": "Are you at the restaurant? If not, how many minutes away?",
    "travel_minutes": "How many minutes from pickup to the customer?",
    "pickup": "Is order 104 already collected, or still waiting at the restaurant?",
}


class CaseError(Exception):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code = code
        self.status = status


def reply(status: str, spoken_text: str, **fields) -> dict:
    return {"status": status, "spoken_text": spoken_text, **fields}


def real_now() -> datetime:
    return datetime.now(UTC)


def local_hhmm(minute: int) -> str:
    return at(minute).strftime("%H:%M")


class CaseService:
    def __init__(self, store: Store, now=real_now, story_start: int = 0):
        self.store = store
        self.now = now
        self.story_start = story_start
        with store.transaction(write=True) as db:
            if db.execute("SELECT 1 FROM runs LIMIT 1").fetchone() is None:
                self._new_run(db)

    def _active(self, db):
        return db.execute("SELECT * FROM runs WHERE active = 1").fetchone()

    def _new_run(self, db):
        db.execute("UPDATE offers SET reason='RUN_RESET' WHERE reason IS NULL AND run IN (SELECT id FROM runs WHERE active=1)")
        db.execute("UPDATE sessions SET active=0 WHERE active=1")
        db.execute("UPDATE runs SET active=0 WHERE active=1")
        run = uuid4().hex
        db.execute("INSERT INTO runs(id,active,minute,created) VALUES (?,1,?,?)",
                   (run, self.story_start, self.now().isoformat()))
        db.execute("INSERT INTO orders VALUES (?,?,?,?,?)", (run, ORDER, dump(ITEMS), TOTAL, dump(list(ITEMS))))
        self._event(db, self._active(db), "operator", "synthetic", run, "run_started", {})
        self._observe(db, self._active(db), "operator", "synthetic", run, {"pickup": Pickup.NOT_COLLECTED})
        return run

    def _event(self, db, run, role, source, event_id, kind, details):
        return db.execute(
            "INSERT INTO events(run,role,source,event_id,real,minute,kind,details) VALUES (?,?,?,?,?,?,?,?)",
            (run["id"], role, source, event_id, self.now().isoformat(), run["minute"], kind, dump(details)),
        ).lastrowid

    def _facts(self, db, run) -> dict:
        rows = db.execute("""
            SELECT o.*, e.minute, e.source FROM effective f
            JOIN observations o ON f.observation=o.id JOIN events e ON o.id=e.id
            WHERE f.run=? ORDER BY o.id
        """, (run["id"],))
        return {(row["role"], row["field"]): Fact(row["id"], load(row["value"]), row["minute"],
                row["source"], row["role"], row["field"]) for row in rows}

    def _observe(self, db, run, role, source, event_id, changes, correction=False):
        facts = self._facts(db, run)
        for field, value in changes.items():
            previous = facts.get((role, field))
            if previous is not None and previous.value == value:
                refreshed = field in STORY_ESTIMATES and previous.minute != run["minute"]
                if not refreshed:
                    continue
            observation = self._event(db, run, role, source, event_id, "fact_updated", {
                "field": field, "value": value, "correction": correction,
            })
            db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?)",
                       (observation, run["id"], role, field, dump(value), previous.id if previous else None))
            db.execute("""
                INSERT INTO effective VALUES (?,?,?,?)
                ON CONFLICT(run,role,field) DO UPDATE SET observation=excluded.observation
            """, (run["id"], role, field, observation))

    def _set_state(self, db, run, state: State):
        db.execute("UPDATE runs SET state=? WHERE id=?", (state, run["id"]))

    def _receipt(self, db, run):
        row = db.execute("SELECT receipt FROM resolutions WHERE run=? AND order_id=?", (run["id"], ORDER)).fetchone()
        return load(row["receipt"]) if row else None

    def _assessment(self, db, run, immediate=False):
        return assess(self._facts(db, run), run["minute"], platform_delayed=bool(run["delayed"]), immediate=immediate)

    def _reason(self, row, a):
        if row["reason"]:
            return row["reason"]
        if self.now() >= datetime.fromisoformat(row["expires"]):
            return "QUOTE_EXPIRED"
        return material_change(load(row["snapshot"]), a)

    def _retire(self, db, run, event, role, source):
        active = db.execute("SELECT * FROM offers WHERE run=? AND reason IS NULL", (run["id"],)).fetchall()
        retired = []
        for row in active:
            reason = self._reason(row, self._assessment(db, run, bool(row["immediate"])))
            if reason:
                retired.append(row["number"])
                db.execute("UPDATE offers SET reason=? WHERE id=?", (reason, row["id"]))
                self._event(db, run, role, source, event, "offer_retired", {"number": row["number"], "reason": reason})
        if retired and len(retired) == len(active) and run["state"] in (State.OFFERED, State.AWAITING_CONFIRMATION):
            self._set_state(db, run, State.GATHERING)

    def new_session(self, role: Role, source: str, *, fresh=False, language="en") -> str:
        with self.store.transaction(write=True) as db:
            run = self._active(db)
            return self._new_session(db, run, role, source, fresh=fresh, language=language)

    def _new_session(self, db, run, role, source, *, fresh, language):
        row = db.execute("SELECT id FROM sessions WHERE run=? AND role=? AND source=? AND active=1",
                         (run["id"], role, source)).fetchone()
        if row and not fresh:
            return row["id"]
        if row:
            self._close_session(db, row["id"])
        session = secrets.token_urlsafe(24)
        expires = (self.now() + timedelta(minutes=8)).isoformat() if source == "voice" else None
        db.execute("INSERT INTO sessions(id,run,role,source,expires,language) VALUES (?,?,?,?,?,?)",
                   (session, run["id"], role, source, expires, language))
        return session

    def _close_session(self, db, session):
        db.execute("UPDATE sessions SET active=0 WHERE id=?", (session,))
        db.execute("UPDATE offers SET reason='SESSION_ENDED' WHERE session=? AND reason IS NULL", (session,))
        row = db.execute("SELECT run FROM sessions WHERE id=?", (session,)).fetchone()
        if row is not None:
            db.execute("""UPDATE runs SET state='GATHERING'
                          WHERE id=? AND state IN ('OFFERED','AWAITING_CONFIRMATION')
                          AND NOT EXISTS (SELECT 1 FROM offers WHERE run=? AND reason IS NULL)""",
                       (row["run"], row["run"]))

    def close_voice(self, session):
        with self.store.transaction(write=True) as db:
            row = db.execute("SELECT source FROM sessions WHERE id=?", (session,)).fetchone()
            if row is not None and row["source"] == "voice":
                self._close_session(db, session)

    def _cached(self, db, run, scope, event_id, payload):
        cached = db.execute("SELECT * FROM inbound WHERE run=? AND scope=? AND event_id=?",
                            (run["id"], scope, event_id)).fetchone()
        if cached is None:
            return None
        if cached["request"] != payload:
            raise CaseError("EVENT_ID_REUSED")
        return load(cached["response"])

    def _remember(self, db, run, scope, event_id, payload, response):
        db.execute("INSERT INTO inbound VALUES (?,?,?,?,?)", (run["id"], scope, event_id, payload, dump(response)))

    def command(self, session_id: str, source: str, tool: Tool, command, role: Role | None = None):
        is_bootstrap = isinstance(command, Save) and command.field == "bootstrap"
        is_receipt_lookup = isinstance(command, Options) and command.mode == "receipt"
        with self.store.transaction(write=not (is_bootstrap or is_receipt_lookup)) as db:
            session = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            if session is None or session["source"] != source or (role and session["role"] != role):
                raise CaseError("UNKNOWN_SESSION", 403)
            run = self._active(db)
            if (not session["active"] or session["run"] != run["id"]
                    or (session["expires"] and self.now() >= datetime.fromisoformat(session["expires"]))):
                raise CaseError("SESSION_CLOSED", 410)
            if tool in (Tool.GET_OPTIONS, Tool.CONFIRM_CHOICE) and session["role"] != Role.CUSTOMER:
                raise CaseError("ROLE_FORBIDDEN", 403)
            if is_bootstrap:
                result = self._bootstrap(db, run, session)
                if source == "voice":
                    result.update(self._next_turn(session["last_seq"]))
                    if session["role"] == Role.CUSTOMER and session["spoken_offer"] and session["spoken_choices"]:
                        result["spoken_offer_id"] = session["spoken_offer"]
                return result
            if is_receipt_lookup:
                return self._options(db, run, session, command)
            payload = dump([tool, command.model_dump(mode="json")])
            cached = self._cached(db, run, session_id, command.event_id, payload)
            if cached is not None:
                return cached
            if source == "voice" and command.sequence is None:
                raise CaseError("SEQUENCE_REQUIRED", 422)
            if command.sequence is not None and command.sequence <= session["last_seq"]:
                raise CaseError("OUT_OF_ORDER")
            if command.sequence is not None:
                db.execute("UPDATE sessions SET last_seq=? WHERE id=?", (command.sequence, session_id))
            if isinstance(command, Save):
                response = self._save(db, run, session, command)
            elif isinstance(command, Options):
                response = self._options(db, run, session, command)
            elif isinstance(command, Confirm):
                response = self._confirm(db, run, session, command)
            else:
                response = self._human(db, run, session, command)
            if source == "voice":
                response.update(self._next_turn(command.sequence))
            self._remember(db, run, session_id, command.event_id, payload, response)
            LOG.info("request_id=%s run=%s role=%s event=%s outcome=%s", request_id.get(), run["id"],
                     session["role"], tool, response["status"])
            return response

    @staticmethod
    def _next_turn(previous: int) -> dict:
        sequence = previous + 1
        return {"next_sequence": sequence, "next_event_id": f"e{sequence}"}

    def _instructions(self, session, receipt):
        if session["role"] == Role.CUSTOMER:
            return reply("RESOLVED", "This order already has a simulated receipt.", receipt=receipt)
        if receipt["choice"] == Choice.CANCEL_ALL:
            text = "Order 104 is closed. Do not hand off or pick up this order."
        elif session["role"] == Role.RIDER:
            text = "Pick up the confirmed basket for order 104 when it is ready. Follow normal safe handoff."
        else:
            items = ", ".join(map(item_name, receipt["kept"]))
            text = f"Prepare the confirmed basket for order 104: {items}."
        return reply("RESOLVED", text, instruction=text)

    def _bootstrap(self, db, run, session):
        receipt = self._receipt(db, run)
        if receipt:
            return self._instructions(session, receipt)
        if run["state"] == State.REVIEW:
            return reply("REVIEW_QUEUED", "This case is waiting for human review.")
        if run["clarification"]:
            question = load(run["clarification"])
            if session["role"] == question["role"]:
                return reply("CLARIFICATION", question["question"], missing_fields=["pickup"])
            return reply("CLARIFICATION", "I’m waiting for a pickup recheck.")
        a = self._assessment(db, run)
        facts = self._facts(db, run)
        fields = {
            Role.CUSTOMER: ("confirmed_deadline",),
            Role.RESTAURANT: ("full_wait", "partial_wait", "removable", "packed", "pickup"),
            Role.RIDER: ("rider_safe", "arrival_wait", "travel_minutes", "pickup"),
        }[session["role"]]
        missing = [field for field in fields if field in a.missing or (
            field == "pickup" and (session["role"], "pickup") not in facts)]
        if session["role"] == Role.RIDER and facts.get((Role.RIDER, "safe")) and not facts[(Role.RIDER, "safe")].value:
            missing = ["rider_safe"]
        text = QUESTIONS[missing[0]] if missing else "Your case facts are up to date."
        details = {"missing_fields": missing, "demo_time": clock(run["minute"])}
        if session["role"] == Role.CUSTOMER:
            details.update(deadline_local=local_hhmm(a.deadline) if a.deadline is not None else None,
                           deadline_confirmed=a.confirmed)
            if a.deadline is not None and not a.confirmed:
                text = f"So, by {clock(a.deadline)}. Is that right?"
        return reply("BOOTSTRAP", text, **details)

    def _parse_value(self, field, value):
        if field in {"full_wait", "partial_wait", "arrival_wait", "travel_minutes", "deadline_in_minutes"}:
            if not re.fullmatch(r"[0-9]{1,3}", value) or not 0 <= int(value) <= 180:
                raise CaseError("INVALID_MINUTES", 422)
            return int(value)
        if field in {"no_substitution", "removable", "unreachable", "safe"}:
            if value not in ("true", "false"):
                raise CaseError("INVALID_BOOLEAN", 422)
            return value == "true"
        if field in {"must_have", "allow_omit", "packed"}:
            items = value.split(",") if value else []
            if len(items) != len(set(items)) or any(item not in ITEMS for item in items):
                raise CaseError("INVALID_ITEMS", 422)
            return sorted(items)
        if field == "pickup":
            if value not in (Pickup.COLLECTED, Pickup.NOT_COLLECTED, Pickup.UNKNOWN):
                raise CaseError("INVALID_PICKUP", 422)
        return value

    def _save(self, db, run, session, cmd):
        role, source = session["role"], session["source"]
        if cmd.field not in ROLE_FIELDS[role]:
            raise CaseError("ROLE_FORBIDDEN", 403)
        receipt = self._receipt(db, run)
        if receipt:
            self._event(db, run, role, source, cmd.event_id, "late_review_note", {"reason": "ALREADY_RESOLVED"})
            return self._instructions(session, receipt)
        if run["state"] == State.REVIEW:
            return reply("REVIEW_QUEUED", "This case is waiting for human review.")
        facts = self._facts(db, run)
        field, value = cmd.field, self._parse_value(cmd.field, cmd.value)
        old = facts.get((Role.CUSTOMER, "deadline"))
        if field == "interrupt":
            db.execute("UPDATE sessions SET spoken_choices=NULL WHERE id=?", (session["id"],))
            self._event(db, run, role, source, cmd.event_id, "interrupted", {})
            return reply("INTERRUPTED", "I’m listening. What changed?")
        if field in ("deadline_local", "deadline_in_minutes"):
            if field == "deadline_local":
                if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
                    return reply("NEEDS_CLARIFICATION", "What exact time should I use, including morning or afternoon?")
                hour, minute = map(int, value.split(":"))
                target = hour * 60 + minute - (12 * 60 + 45)
            else:
                target = int(value) + run["minute"]
            if old and (not cmd.correction or old.value == target):
                target = old.value
            else:
                self._observe(db, run, role, source, cmd.event_id,
                              {"deadline": target, "deadline_confirmed": False}, cmd.correction)
                self._retire(db, run, cmd.event_id, role, source)
            current = self._facts(db, run).get((role, "deadline_confirmed"))
            if current and current.value:
                return reply("SAVED", f"Your confirmed deadline is {clock(target)}.", deadline_local=local_hhmm(target))
            return reply("NEEDS_READBACK", f"So, by {clock(target)}. Is that right?", deadline_local=local_hhmm(target))
        if field == "verify_deadline":
            if source == "voice" and value == "true" and old is not None:
                # Some voice agents express an affirmative as a boolean. Bind it
                # to the exact deadline read back by this session.
                rows = db.execute(
                    "SELECT response FROM inbound WHERE run=? AND scope=? ORDER BY rowid DESC",
                    (run["id"], session["id"]),
                )
                for row in rows:
                    previous_reply = load(row["response"])
                    if previous_reply.get("status") == "NEEDS_READBACK":
                        if previous_reply.get("deadline_local") == local_hhmm(old.value):
                            value = previous_reply["deadline_local"]
                        break
            if old is None or value != local_hhmm(old.value):
                return reply("NEEDS_CLARIFICATION", "Please verify the exact deadline I just read back.")
            changes = {"deadline_confirmed": True}
        else:
            previous = facts.get((role, field))
            if role == Role.RIDER and field in {"arrival_wait", "travel_minutes", "pickup"}:
                safe = facts.get((role, "safe"))
                if safe is None or not safe.value:
                    return reply("SAFETY_STOP", "We can stop here. We’ll wait until you’re safely stopped.")
            if (role == Role.CUSTOMER or field == "pickup") and previous and previous.value != value and not cmd.correction:
                return reply("NEEDS_CLARIFICATION", "Is this a correction to your earlier preference?")
            changes = {field: value + run["minute"] if field in {"full_wait", "partial_wait", "arrival_wait"} else value}
            if role == Role.RIDER and field == "safe" and value is False:
                changes.update(arrival_wait=None, travel_minutes=None)
        self._observe(db, run, role, source, cmd.event_id, changes, cmd.correction)
        self._retire(db, run, cmd.event_id, role, source)
        if field == "pickup":
            result = self._check_conflict(db, self._active(db), session, cmd.event_id, responded=True)
            if result is not None:
                return result
        if role == Role.RIDER and field == "safe" and value is False:
            return reply("SAFETY_STOP", "Let’s stop here. We’ll recheck travel when you’re safely stopped.")
        if field == "verify_deadline":
            return reply("SAVED", f"Your deadline is {clock(old.value)}.", deadline_local=local_hhmm(old.value))
        if field in {"full_wait", "partial_wait", "arrival_wait"}:
            spoken = f"Recorded {field.replace('_', ' ')} for {clock(changes[field])}."
        elif field == "travel_minutes":
            spoken = f"Recorded {value} minutes of travel after pickup."
        elif field == "pickup":
            spoken = {Pickup.COLLECTED: "Recorded already collected.", Pickup.NOT_COLLECTED: "Recorded still waiting for pickup.",
                      Pickup.UNKNOWN: "Recorded pickup status as unknown."}[value]
        else:
            spoken = "I’ve saved that update."
        return reply("SAVED", spoken)

    def _check_conflict(self, db, run, session, event, *, responded=False):
        a = self._assessment(db, run)
        clarification = load(run["clarification"]) if run["clarification"] else None
        if a.pickup == Pickup.DISPUTED and clarification is None:
            reports = db.execute("""SELECT role, value FROM observations
                                    WHERE run=? AND field='pickup' AND role IN ('restaurant','rider')
                                    AND value IN ('"COLLECTED"','"NOT_COLLECTED"')
                                    ORDER BY id""", (run["id"],)).fetchall()
            first = reports[0]["role"]
            clarification = {"role": first, "question": QUESTIONS["pickup"]}
            db.execute("UPDATE runs SET clarification=? WHERE id=?", (dump(clarification), run["id"]))
            self._set_state(db, run, State.CLARIFICATION)
            self._event(db, run, session["role"], session["source"], event, "pickup_clarification", clarification)
        elif clarification and responded and session["role"] == clarification["role"]:
            if a.pickup == Pickup.DISPUTED or self._facts(db, run)[(session["role"], "pickup")].value == Pickup.UNKNOWN:
                return self._queue(db, run, session, event, "PICKUP_UNRESOLVED")
            db.execute("UPDATE runs SET clarification=NULL WHERE id=?", (run["id"],))
            self._set_state(db, run, State.GATHERING)
            return None
        if clarification:
            text = clarification["question"] if session["role"] == clarification["role"] else "Pickup reports differ. I’m waiting for one recheck."
            return reply("CLARIFICATION", text, reason_codes=["PICKUP_DISPUTED"])
        return None

    def _queue(self, db, run, session, event, reason):
        existing = db.execute("SELECT * FROM reviews WHERE run=?", (run["id"],)).fetchone()
        if existing is None:
            a = self._assessment(db, run)
            summary = {
                "order_id": ORDER, "items": list(ITEMS), "deadline": clock(a.deadline),
                "unresolved_question": load(run["clarification"]) if run["clarification"] else None,
                "facts": [self._fact_view(fact, run) for fact in self._facts(db, run).values()
                          if fact.role in ROLE_FIELDS],
                "offers": [self._offer_view(row, self._reason(row, self._assessment(db, run, bool(row["immediate"]))))
                           for row in db.execute("SELECT * FROM offers WHERE run=? ORDER BY number", (run["id"],))],
            }
            review_id = f"REV-{uuid4().hex[:8].upper()}"
            db.execute("INSERT INTO reviews VALUES (?,?,?,?,?)",
                       (run["id"], review_id, reason, dump(summary), self.now().isoformat()))
            db.execute("UPDATE offers SET reason='REVIEW_QUEUED' WHERE run=? AND reason IS NULL", (run["id"],))
            if run["state"] != State.RESOLVED:
                self._set_state(db, run, State.REVIEW)
            self._event(db, run, session["role"], session["source"], event, "review_queued", {"reason": reason})
        else:
            review_id = existing["id"]
            if reason == "EMERGENCY" and existing["reason"] != reason:
                db.execute("UPDATE reviews SET reason=? WHERE run=?", (reason, run["id"]))
                self._event(db, run, session["role"], session["source"], event, "review_queued", {"reason": reason})
        text = "I’ve queued this case for a person to review."
        if reason == "EMERGENCY":
            text = "If you’re in India and need immediate help, call 112. I’ve flagged the case for a person."
        active_reason = reason if not existing or reason == "EMERGENCY" else existing["reason"]
        return reply("REVIEW_QUEUED", text, review_id=review_id, reason_codes=[active_reason])

    def _human(self, db, run, session, cmd):
        return self._queue(db, run, session, cmd.event_id, cmd.reason)

    def _issue(self, db, run, session, event, a, immediate):
        offer_id = secrets.token_urlsafe(24)
        number = db.execute("SELECT COALESCE(MAX(number),0)+1 FROM offers WHERE run=?", (run["id"],)).fetchone()[0]
        issued = self.now()
        expires = issued + timedelta(seconds=QUOTE_SECONDS)
        db.execute("""INSERT INTO offers(id,run,session,number,issued,expires,snapshot,immediate)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (offer_id, run["id"], session["id"], number, issued.isoformat(), expires.isoformat(),
                    dump(a.snapshot()), immediate))
        self._set_state(db, run, State.OFFERED)
        self._event(db, run, session["role"], session["source"], event, "offer_issued", {"number": number})
        return db.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()

    def _offer_fields(self, offer, choices=None):
        options = load(offer["snapshot"])["options"]
        if choices is not None:
            options = [o for o in options if o["choice"] in choices]
        return {"offer_id": offer["id"], "offer_number": offer["number"], "expires_at": offer["expires"], "options": options}

    def _present(self, db, run, session, event, offer, choice=None):
        data = self._offer_fields(offer, [choice] if choice else None)
        if not data["options"]:
            return reply("CHOICE_UNAVAILABLE", "That choice is unavailable for this offer.")
        choices = [o["choice"] for o in data["options"]]
        db.execute("UPDATE sessions SET spoken_offer=?, spoken_choices=? WHERE id=?",
                   (offer["id"], dump(choices), session["id"]))
        self._set_state(db, run, State.AWAITING_CONFIRMATION)
        self._event(db, run, session["role"], session["source"], event, "offer_readback",
                    {"number": offer["number"], "choices": choices})
        text = " ".join(o["readback"] for o in data["options"])
        question = " Do you confirm this choice?" if len(choices) == 1 else " Which option do you choose?"
        return reply("AWAITING_CONFIRMATION", text + question, **data)

    def _owned_offer(self, db, run, session, offer_id):
        row = db.execute("SELECT * FROM offers WHERE id=? AND run=? AND session=?",
                         (offer_id, run["id"], session["id"])).fetchone()
        if row is None:
            raise CaseError("UNKNOWN_OFFER", 404)
        return row

    def _options(self, db, run, session, cmd):
        receipt = self._receipt(db, run)
        if receipt:
            return self._instructions(session, receipt)
        if cmd.mode == "receipt":
            return reply("NO_RECEIPT", "No order change has been committed.")
        if run["state"] == State.REVIEW:
            return reply("REVIEW_QUEUED", "This case is waiting for human review.")
        if cmd.mode == "informational":
            db.execute("UPDATE sessions SET spoken_choices=NULL WHERE id=?", (session["id"],))
            a = self._assessment(db, run)
            text = ("If full cancellation is eligible, the simulated refund is 480 rupees. "
                    "Your order is unchanged.")
            return reply("INFORMATIONAL", text, options=[option(choice, a) for choice in a.choices],
                         reason_codes=[a.reason])
        conflict = self._check_conflict(db, run, session, cmd.event_id)
        if conflict:
            return conflict
        self._retire(db, run, cmd.event_id, session["role"], session["source"])
        if cmd.mode == "readback":
            if not cmd.choice or not cmd.offer_id:
                raise CaseError("READBACK_REQUIRES_OFFER_AND_CHOICE", 422)
            offer = self._owned_offer(db, run, session, cmd.offer_id)
            reason = self._reason(offer, self._assessment(db, run, bool(offer["immediate"])))
            if reason:
                return self._requote(db, run, session, cmd.event_id, offer, reason)
            return self._present(db, run, session, cmd.event_id, offer, cmd.choice)
        immediate = cmd.mode == "immediate_cancel"
        a = self._assessment(db, run, immediate)
        if a.reason in {"ALREADY_COLLECTED", "ON_TIME_CANCEL_REVIEW"} or (
            a.reason == "KITCHEN_UNREACHABLE" and not a.choices
        ):
            return self._queue(db, run, session, cmd.event_id, a.reason)
        if not a.choices:
            missing = list(a.missing)
            text = QUESTIONS.get(missing[0], "I can queue a person to review this.") if missing else "I can queue a person to review this."
            return reply("GATHERING", text, missing_fields=missing, reason_codes=[a.reason])
        offer = db.execute("""SELECT * FROM offers WHERE run=? AND session=? AND reason IS NULL AND immediate=?
                              ORDER BY number DESC LIMIT 1""", (run["id"], session["id"], immediate)).fetchone()
        if offer is None:
            offer = self._issue(db, run, session, cmd.event_id, a, immediate)
        return self._present(db, run, session, cmd.event_id, offer)

    def _requote(self, db, run, session, event, old, reason):
        a = self._assessment(db, run, bool(old["immediate"]))
        details = {"old_offer_id": old["id"], "reason": reason, "reason_codes": [reason],
                   "needs_fresh_confirmation": True, "partial_eta": clock(a.partial_eta)}
        prefix = "That offer has changed. "
        if reason == "QUOTE_EXPIRED":
            prefix = "That offer expired. "
        if reason == "ETA_CROSSED_CUTOFF" and a.partial_eta is not None:
            prefix = f"The order without the starter is now estimated for {clock(a.partial_eta)}. "
        if a.reason in {"ALREADY_COLLECTED", "ON_TIME_CANCEL_REVIEW"} or (a.reason == "KITCHEN_UNREACHABLE" and not a.choices):
            queued = self._queue(db, run, session, event, a.reason)
            return reply("REQUOTE_REQUIRED", prefix + queued["spoken_text"], review_id=queued["review_id"], **details)
        if not a.choices or run["state"] in (State.REVIEW, State.CLARIFICATION):
            return reply("REQUOTE_REQUIRED", prefix + "No automated decision is available yet.", **details)
        row = self._issue(db, run, session, event, a, bool(old["immediate"]))
        proposed = self._present(db, run, session, event, row)
        return reply("REQUOTE_REQUIRED", prefix + proposed.pop("spoken_text"),
                     new_offer_id=row["id"], **details, **{k: v for k, v in proposed.items() if k != "status"})

    def _consent(self, db, run, session, cmd, event_type, outcome, offer):
        event_id = self._event(db, run, session["role"], session["source"], cmd.event_id, event_type,
                               {"number": offer["number"], "choice": cmd.choice, "outcome": outcome})
        db.execute("INSERT INTO consents VALUES (?,?,?,?)", (event_id, offer["id"], cmd.choice, outcome))

    def _confirm(self, db, run, session, cmd):
        offer = self._owned_offer(db, run, session, cmd.offer_id)
        receipt = self._receipt(db, run)
        if receipt:
            return self._instructions(session, receipt)
        if run["state"] == State.REVIEW:
            return reply("REVIEW_QUEUED", "This case is waiting for human review.")
        if cmd.intent in ("conditional", "hypothetical"):
            db.execute("UPDATE sessions SET spoken_choices=NULL WHERE id=?", (session["id"],))
            return reply("DECISION_REQUIRED", "I’ll wait for an explicit decision after the offer is read back.")
        if session["spoken_offer"] != offer["id"]:
            return reply("OFFER_NOT_LAST_SPOKEN", "Please respond to the offer as it was last read back.")
        a = self._assessment(db, run, bool(offer["immediate"]))
        self._set_state(db, run, State.CHECKING)
        self._event(db, run, session["role"], session["source"], cmd.event_id, "checking", {"number": offer["number"]})
        choices = load(session["spoken_choices"]) if session["spoken_choices"] else []
        choice = cmd.choice if cmd.intent == "explicit_choice" else (choices[0] if len(choices) == 1 else None)
        order = db.execute("SELECT * FROM orders WHERE run=? AND order_id=?", (run["id"], ORDER)).fetchone()
        current = option(Choice(choice), a) if choice in choices and choice in a.choices else None
        if current and (current["refund_paise"] + current["retained_paise"] != order["total"]
                        or min(current["refund_paise"], current["retained_paise"]) < 0):
            self._consent(db, run, session, cmd, "approval_rejected", "AMOUNT_MISMATCH", offer)
            return self._queue(db, self._active(db), session, cmd.event_id, "AMOUNT_MISMATCH")
        reason = self._reason(offer, a)
        if reason or run["clarification"]:
            reason = reason or "PICKUP_DISPUTED"
            db.execute("UPDATE offers SET reason=? WHERE id=? AND reason IS NULL", (reason, offer["id"]))
            self._consent(db, run, session, cmd, "approval_rejected", reason, offer)
            self._set_state(db, run, State.CLARIFICATION if run["clarification"] else State.GATHERING)
            return self._requote(db, self._active(db), session, cmd.event_id, offer, reason)
        if current is None:
            self._set_state(db, run, State.AWAITING_CONFIRMATION)
            if not choices:
                return reply("READBACK_REQUIRED", "I need to read the offer back before I can take your decision.")
            if choice is None:
                return reply("AMBIGUOUS", "Which option do you choose?")
            return reply("CHOICE_NOT_PRESENTED", "I need to read that choice back before you confirm it.")
        recorded = self.now().isoformat()
        result = {**current, "receipt_id": f"BOL-R-{uuid4().hex[:8].upper()}",
                  "order_id": ORDER, "original_paise": order["total"], "original_label": money(order["total"]),
                  "offer_id": offer["id"], "offer_number": offer["number"], "recorded_at": recorded, "simulated": True}
        db.execute("INSERT INTO resolutions VALUES (?,?,?)", (run["id"], ORDER, dump(result)))
        db.execute("UPDATE orders SET current_items=? WHERE run=? AND order_id=?", (dump(result["kept"]), run["id"], ORDER))
        if result["refund_paise"]:
            db.execute("INSERT INTO refunds VALUES (?,?,?)", (run["id"], ORDER, result["refund_paise"]))
        self._consent(db, run, session, cmd, "confirmation_committed", "RESOLVED", offer)
        db.execute("UPDATE offers SET reason='CASE_RESOLVED' WHERE run=? AND id<>? AND reason IS NULL", (run["id"], offer["id"]))
        self._set_state(db, run, State.RESOLVED)
        self._event(db, run, session["role"], session["source"], cmd.event_id, "receipt",
                    {"receipt_id": result["receipt_id"], "number": offer["number"], "refund_paise": result["refund_paise"]})
        return reply("RESOLVED", f"Confirmed. {current['readback']}", receipt=result)

    def presenter(self, cmd: Demo):
        with self.store.transaction(write=True) as db:
            run = self._active(db)
            payload = dump(cmd.model_dump(mode="json"))
            if cached := self._cached(db, run, "presenter", cmd.event_id, payload):
                return cached
            if cmd.run_id != run["id"]:
                raise CaseError("RUN_CLOSED", 410)
            if cmd.action in {"reset", "purge"}:
                if cmd.action == "purge":
                    db.execute("PRAGMA secure_delete = ON")
                    db.execute("DELETE FROM runs")
                new_id = self._new_run(db)
                run = self._active(db)
                response = {"status": "OK", "run_id": new_id}
            else:
                response = self._presenter_update(db, run, cmd)
            self._remember(db, run, "presenter", cmd.event_id, payload, response)
            return response

    def _presenter_update(self, db, run, cmd):
        if self._receipt(db, run):
            self._event(db, run, "operator", "synthetic", cmd.event_id, "late_review_note", {"reason": "ALREADY_RESOLVED"})
            return {"status": "ALREADY_RESOLVED", "run_id": run["id"]}
        if run["state"] == State.REVIEW:
            return {"status": "REVIEW_QUEUED", "run_id": run["id"]}
        if cmd.action == "seed-partners" and run["seeded"]:
            return {"status": "ALREADY_SEEDED", "run_id": run["id"]}
        target = run["minute"]
        if cmd.action == "advance":
            target += cmd.minutes
        elif cmd.action == "seed-partners":
            target = max(1, target)
        elif cmd.action == "delay":
            target += 1
        if target != run["minute"]:
            if target > 180:
                raise CaseError("DEMO_CLOCK_LIMIT")
            db.execute("UPDATE runs SET minute=? WHERE id=?", (target, run["id"]))
            run = self._active(db)
            self._event(db, run, "operator", "synthetic", cmd.event_id, "clock_advanced", {"minute": target})

        def synthetic(role, field, value, correction=False):
            session_id = self._new_session(db, run, role, "synthetic", fresh=False, language="en")
            session = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            return self._save(db, self._active(db), session, Save(event_id=cmd.event_id, field=field,
                                                                 value=value, correction=correction))

        if cmd.action == "seed-partners":
            for role, values in {
                Role.RESTAURANT: {"full_wait": "20", "partial_wait": "0", "removable": "true",
                                  "packed": "biryani,lime_soda", "pickup": "NOT_COLLECTED"},
                Role.RIDER: {"safe": "true", "arrival_wait": "0", "travel_minutes": "8", "pickup": "NOT_COLLECTED"},
            }.items():
                for field, value in values.items():
                    synthetic(role, field, value)
            db.execute("UPDATE runs SET seeded=1 WHERE id=?", (run["id"],))
        elif cmd.action == "delay":
            synthetic(Role.RESTAURANT, "partial_wait", "10", correction=True)
            self._event(db, run, "restaurant", "synthetic", cmd.event_id, "packing_delay", {"ready": target + 10})
        elif cmd.action == "inject":
            if cmd.kind in {"collected", "conflict"}:
                synthetic(Role.RESTAURANT, "pickup", "COLLECTED", correction=True)
                if cmd.kind == "conflict":
                    rider = self._facts(db, run).get((Role.RIDER, "pickup"))
                    if rider is None or rider.value != Pickup.NOT_COLLECTED:
                        synthetic(Role.RIDER, "safe", "true")
                        synthetic(Role.RIDER, "pickup", "NOT_COLLECTED", correction=True)
            elif cmd.kind == "unreachable":
                synthetic(Role.RESTAURANT, "unreachable", "true", correction=True)
            elif cmd.kind in {"platform-delayed", "platform-not-delayed"}:
                db.execute("UPDATE runs SET delayed=? WHERE id=?", (cmd.kind == "platform-delayed", run["id"]))
                self._event(db, run, "operator", "synthetic", cmd.event_id, "platform_flag",
                            {"delayed": cmd.kind == "platform-delayed"})
            else:
                raise CaseError("SCENARIO_REQUIRED", 422)
        self._retire(db, self._active(db), cmd.event_id, "operator", "synthetic")
        return {"status": "OK", "run_id": run["id"]}

    def _fact_view(self, fact, run):
        time_fields = {"full_wait", "partial_wait", "arrival_wait", "deadline"}
        value = clock(fact.value) if fact.field in time_fields else fact.value
        return {"id": fact.id, "field": fact.field, "role": fact.role, "source": fact.source,
                "value": value, "time": clock(fact.minute),
                "stale": fact.field in STORY_ESTIMATES and run["minute"] - fact.minute > STALE_MINUTES}

    def _candidate(self, choice, a, frozen):
        view = option(choice, a)
        eligible = choice in a.choices and not frozen
        if eligible:
            reason = ""
        elif frozen:
            reason = "Case decision closed or paused"
        elif a.pickup in (Pickup.COLLECTED, Pickup.DISPUTED):
            reason = "Pickup requires review"
        elif choice == Choice.KEEP_FULL:
            reason = "Misses safety cutoff" if a.full_eta is not None and a.confirmed else "Delivery window pending"
        elif choice == Choice.OMIT_STARTER:
            if a.partial_eta is None or not a.confirmed:
                reason = "Delivery window pending"
            elif not a.on_time(a.partial_eta):
                reason = "Misses safety cutoff"
            elif a.on_time(a.full_eta):
                reason = "Full basket is on time"
            else:
                reason = "Removal or packing unverified"
        else:
            reason = "Requires a person" if a.on_time(a.full_eta) else "Eligibility pending"
        return view | {"eligible": eligible, "reason": reason}

    def _offer_view(self, offer, reason):
        snapshot = load(offer["snapshot"])
        remaining = max(0, int((datetime.fromisoformat(offer["expires"]) - self.now()).total_seconds() + .999))
        fields = self._offer_fields(offer)
        fields.pop("offer_id")
        return {**fields, "reason": reason, "remaining_seconds": remaining if reason is None else 0,
                "partial_eta": clock(snapshot["partial_eta"]), "full_eta": clock(snapshot["full_eta"])}

    def projection(self):
        with self.store.transaction() as db:
            run = self._active(db)
            a = self._assessment(db, run)
            receipt = self._receipt(db, run)
            review = db.execute("SELECT * FROM reviews WHERE run=?", (run["id"],)).fetchone()
            offers = []
            for row in db.execute("SELECT * FROM offers WHERE run=? ORDER BY number", (run["id"],)):
                settled = receipt and receipt["offer_id"] == row["id"]
                reason = "COMMITTED" if settled else self._reason(row, self._assessment(db, run, bool(row["immediate"])))
                offers.append(self._offer_view(row, reason))
            timeline = [
                {"id": e["id"], "role": e["role"], "source": e["source"], "time": clock(e["minute"]),
                 "real_at": e["real"], "kind": e["kind"], "details": load(e["details"])}
                for e in db.execute("SELECT * FROM events WHERE run=? ORDER BY id DESC LIMIT 80", (run["id"],))
            ]
            refunds = db.execute("SELECT COUNT(*) FROM refunds WHERE run=?", (run["id"],)).fetchone()[0]
            order = db.execute("SELECT * FROM orders WHERE run=? AND order_id=?", (run["id"], ORDER)).fetchone()
            status = run["state"]
            if status in (State.OFFERED, State.AWAITING_CONFIRMATION) and all(o["reason"] for o in offers):
                status = State.GATHERING
            return {
                "run_id": run["id"], "revision": timeline[0]["id"], "state": status, "order_id": ORDER,
                "demo_minute": run["minute"], "demo_time": clock(run["minute"]),
                "deadline": clock(a.deadline), "deadline_local": local_hhmm(a.deadline) if a.deadline is not None else None,
                "deadline_confirmed": a.confirmed, "cutoff": clock(a.cutoff), "cutoff_minute": a.cutoff,
                "deadline_minute": a.deadline, "original_label": money(order["total"]),
                "items": [{"id": item, "name": item_name(item), "price": money(paise)} for item, paise in load(order["items"]).items()],
                "current_items": load(order["current_items"]), "pickup": a.pickup, "platform_delayed": bool(run["delayed"]),
                "partners_seeded": bool(run["seeded"]), "missing_fields": list(a.missing), "reason": a.reason,
                "full_eta": clock(a.full_eta), "full_eta_minute": a.full_eta, "full_on_time": a.on_time(a.full_eta),
                "partial_eta": clock(a.partial_eta), "partial_eta_minute": a.partial_eta, "partial_on_time": a.on_time(a.partial_eta),
                "candidates": [self._candidate(choice, a, bool(review or run["clarification"] or receipt)) for choice in Choice],
                "facts": [self._fact_view(fact, run) for fact in self._facts(db, run).values() if fact.role in ROLE_FIELDS],
                "offers": offers, "timeline": timeline, "receipt": receipt, "refund_count": refunds,
                "clarification": load(run["clarification"]) if run["clarification"] and not review else None,
                "review": {"id": review["id"], "reason": review["reason"], "summary": load(review["summary"])} if review else None,
            }
