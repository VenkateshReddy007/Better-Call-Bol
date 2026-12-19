from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.app.api import Settings, create_app
from backend.app.contracts import Confirm, Tool
from backend.app.domain import Role
from backend.app.service import CaseService
from backend.app.storage import Store
from test_core import Driver, app


def prepare(d, *, deadline=None):
    offer = d.guide()
    if deadline:
        d.tool("save_fact", field="deadline_local", value=deadline, correction=True)
        d.tool("save_fact", field="verify_deadline", value=deadline)
        offer = d.tool("get_options", mode="present")
    return offer


def test_hypothetical_deadline_and_interrupts(app):
    with TestClient(app) as client:
        d = Driver(client)
        assert d.tool("get_options", mode="informational")["status"] == "INFORMATIONAL"
        assert d.case()["deadline"] is None
        d.tool("save_fact", field="deadline_in_minutes", value="15")
        d.demo("advance")
        assert d.tool("save_fact", field="deadline_in_minutes", value="15")["deadline_local"] == "13:00"
        assert d.tool("save_fact", field="verify_deadline", value="13:30")["status"] == "NEEDS_CLARIFICATION"
        d.tool("save_fact", field="verify_deadline", value="13:00")
        d.tool("save_fact", field="allow_omit", value="starter")
        d.demo("seed-partners")
        original = d.tool("get_options", mode="present")
        d.tool("save_fact", field="interrupt", value="")
        d.tool("save_fact", field="deadline_local", value="13:30", correction=True)
        d.tool("save_fact", field="verify_deadline", value="13:30")
        outcome = d.choose(original["offer_id"], "OMIT_STARTER")
        assert outcome["status"] == "REQUOTE_REQUIRED"
        d.tool("save_fact", field="interrupt", value="")
        assert d.tool("confirm_choice", offer_id=outcome["offer_id"], intent="contextual_yes")["status"] == "READBACK_REQUIRED"
        new = d.tool("get_options", mode="present")
        kept = d.tool("confirm_choice", offer_id=new["offer_id"], intent="contextual_yes")["receipt"]
        assert (kept["choice"], kept["eta_label"], kept["retained_paise"]) == ("KEEP_FULL", "1:16 PM", 48000)
        assert d.case()["refund_count"] == 0


def test_starter_required_and_unpresented_choice(app):
    with TestClient(app) as client:
        d = Driver(client)
        original = prepare(d)
        read = d.tool("get_options", mode="readback", choice="OMIT_STARTER", offer_id=original["offer_id"])
        assert len(read["options"]) == 1
        assert d.choose(original["offer_id"], "CANCEL_ALL")["status"] == "CHOICE_NOT_PRESENTED"
        d.tool("save_fact", field="must_have", value="biryani,starter", correction=True)
        revised = d.choose(original["offer_id"], "OMIT_STARTER")
        assert revised["status"] == "REQUOTE_REQUIRED"
        assert [o["choice"] for o in revised["options"]] == ["CANCEL_ALL"]
        assert d.case()["refund_count"] == 0


@pytest.mark.parametrize(("minutes", "expected", "qualified"), [("10", "12:58 PM", True), ("11", "12:59 PM", False)])
def test_cutoff(app, minutes, expected, qualified):
    with TestClient(app) as client:
        d = Driver(client)
        prepare(d)
        d.tool("save_fact", Role.RIDER, field="travel_minutes", value=minutes, correction=True)
        case = d.case()
        assert case["partial_eta"] == expected
        assert case["partial_on_time"] is qualified
        assert (case["offers"][0]["reason"] is None) is qualified


def test_one_minute_can_cross_the_cutoff(app):
    with TestClient(app) as client:
        d = Driver(client)
        prepare(d)
        d.tool("save_fact", Role.RIDER, field="travel_minutes", value="10", correction=True)
        d.tool("save_fact", field="deadline_local", value="13:01", correction=True)
        d.tool("save_fact", field="verify_deadline", value="13:01")
        d.tool("save_fact", Role.RIDER, field="travel_minutes", value="11", correction=True)
        quote = d.tool("get_options", mode="present")
        d.tool("save_fact", Role.RIDER, field="travel_minutes", value="12", correction=True)
        assert d.choose(quote["offer_id"], "OMIT_STARTER")["reason"] == "ETA_CROSSED_CUTOFF"


def test_small_changes_compare_to_original(app):
    with TestClient(app) as client:
        d = Driver(client)
        offer = prepare(d, deadline="13:05")
        for travel in ("9", "10"):
            d.tool("save_fact", Role.RIDER, field="travel_minutes", value=travel, correction=True)
            assert d.case()["offers"][-1]["reason"] is None
        d.tool("save_fact", Role.RIDER, field="travel_minutes", value="11", correction=True)
        assert d.case()["offers"][-1]["reason"] == "ETA_CHANGED"
        assert d.choose(offer["offer_id"], "OMIT_STARTER")["status"] == "REQUOTE_REQUIRED"


@pytest.mark.parametrize(("seconds", "status"), [(119, "RESOLVED"), (120, "REQUOTE_REQUIRED")])
def test_quote_ttl_is_real_time(tmp_path, seconds, status):
    start = datetime(2026, 12, 19, 2, tzinfo=UTC)
    real = [start]
    settings = Settings(database=tmp_path / "time.sqlite3")
    svc = CaseService(Store(settings.database), now=lambda: real[0])
    with TestClient(create_app(settings, service=svc)) as client:
        d = Driver(client)
        offer = prepare(d)
        expiry = offer["expires_at"]
        real[0] += timedelta(seconds=seconds)
        assert d.case()["demo_time"] == "12:46 PM"
        assert d.case()["offers"][0]["expires_at"] == expiry
        assert len(d.case()["offers"]) == 1
        assert d.choose(offer["offer_id"], "OMIT_STARTER")["status"] == status


def test_estimate_age_boundary_and_moving_rider(app):
    with TestClient(app) as client:
        d = Driver(client)
        prepare(d)
        d.demo("advance", minutes=5)
        d.demo("advance", minutes=5)
        assert d.case()["full_eta"] == "1:16 PM"
        assert not any(f["stale"] for f in d.case()["facts"])
        d.demo("advance")
        assert d.case()["full_eta"] is None
        assert any(f["stale"] for f in d.case()["facts"])
        result = d.tool("save_fact", Role.RIDER, field="safe", value="false")
        assert result["status"] == "SAFETY_STOP"
        result = d.tool("save_fact", Role.RIDER, field="travel_minutes", value="8")
        assert result["status"] == "SAFETY_STOP"


def test_missing_travel_and_bare_yes_are_safe(app):
    with TestClient(app) as client:
        d = Driver(client)
        d.tool("save_fact", field="deadline_in_minutes", value="15")
        d.tool("save_fact", field="verify_deadline", value="13:00")
        d.tool("save_fact", Role.RESTAURANT, field="full_wait", value="20")
        d.tool("save_fact", Role.RIDER, field="safe", value="true")
        d.tool("save_fact", Role.RIDER, field="arrival_wait", value="0")
        assert d.case()["full_eta"] is None
        assert "travel_minutes" in d.tool("get_options", mode="present")["missing_fields"]
        offered = prepare(d)
        assert d.tool("confirm_choice", offer_id=offered["offer_id"], intent="contextual_yes")["status"] == "AMBIGUOUS"
        assert d.tool("confirm_choice", offer_id=offered["offer_id"], intent="conditional")["status"] == "DECISION_REQUIRED"
        assert d.case()["refund_count"] == 0


def test_immediate_cancel_before_estimates(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = d.tool("get_options", mode="immediate_cancel")
        assert [opt["choice"] for opt in offered["options"]] == ["CANCEL_ALL"]
        assert d.case()["receipt"] is None
        assert d.tool("confirm_choice", offer_id=offered["offer_id"], intent="contextual_yes")["receipt"]["refund_paise"] == 48000


def test_immediate_on_time_routes_to_review(app):
    with TestClient(app) as client:
        d = Driver(client)
        prepare(d, deadline="13:30")
        result = d.tool("get_options", mode="immediate_cancel")
        assert result["reason_codes"] == ["ON_TIME_CANCEL_REVIEW"]
        assert d.case()["state"] == "REVIEW"
        assert d.case()["refund_count"] == 0


def test_dispute_rechecks_first_reporter_once_and_freezes(app):
    with TestClient(app) as client:
        d = Driver(client)
        offer = prepare(d)
        d.demo("inject", kind="conflict")
        case = d.case()
        assert case["clarification"]["role"] == "restaurant"
        assert case["state"] == "CLARIFICATION"
        assert d.choose(offer["offer_id"], "OMIT_STARTER")["reason"] == "PICKUP_DISPUTED"
        assert len([e for e in d.case()["timeline"] if e["kind"] == "pickup_clarification"]) == 1
        result = d.tool("save_fact", Role.RESTAURANT, field="pickup", value="COLLECTED", correction=True)
        assert result["status"] == "REVIEW_QUEUED"
        assert d.case()["review"]["reason"] == "PICKUP_UNRESOLVED"
        assert d.case()["refund_count"] == 0


def test_already_collected_no_money(app):
    with TestClient(app) as client:
        d = Driver(client)
        offer = prepare(d)
        d.tool("save_fact", Role.RIDER, field="pickup", value="COLLECTED", correction=True)
        d.tool("save_fact", Role.RESTAURANT, field="pickup", value="COLLECTED", correction=True)
        assert d.choose(offer["offer_id"], "OMIT_STARTER")["status"] in ("REQUOTE_REQUIRED", "REVIEW_QUEUED")
        assert d.case()["refund_count"] == 0


@pytest.mark.parametrize(("partner", "delayed", "result"), [
    (True, True, "AWAITING_CONFIRMATION"), (False, True, "REVIEW_QUEUED"), (True, False, "REVIEW_QUEUED"),
])
def test_unreachable_requires_rider_and_platform(app, partner, delayed, result):
    with TestClient(app) as client:
        d = Driver(client)
        if partner:
            d.demo("seed-partners")
        if not delayed:
            d.demo("inject", kind="platform-not-delayed")
        d.demo("inject", kind="unreachable")
        quote = d.tool("get_options", mode="present")
        assert quote["status"] == result
        assert d.case()["full_eta"] is None and d.case()["partial_eta"] is None
        if result == "AWAITING_CONFIRMATION":
            assert [o["choice"] for o in quote["options"]] == ["CANCEL_ALL"]


def test_review_deduplication_freezes_transactions(app):
    with TestClient(app) as client:
        d = Driver(client)
        offer = prepare(d)
        review = d.tool("request_human", reason="ALLERGY")
        same = d.tool("request_human", Role.RIDER, reason="CUSTOMER_REQUEST")
        assert same["review_id"] == review["review_id"]
        assert d.choose(offer["offer_id"], "CANCEL_ALL")["status"] == "REVIEW_QUEUED"
        assert d.case()["review"]["summary"]["offers"][0]["offer_number"] == 1
        assert d.case()["refund_count"] == 0


def test_reset_closes_sessions_and_old_presenter_actions(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = prepare(d)
        previous = d.case()["run_id"]
        d.demo("reset")
        assert d.case()["run_id"] != previous
        assert d.case()["demo_time"] == "12:45 PM"
        late = client.post("/api/manual", json={"session": d.sessions[Role.CUSTOMER], "tool": "confirm_choice",
            "command": {"event_id": d.event(), "offer_id": offered["offer_id"], "choice": "CANCEL_ALL", "intent": "explicit_choice"}})
        assert late.status_code == 410
        stale = client.post("/api/demo/delay", json={"action": "delay", "run_id": previous, "event_id": d.event()})
        assert stale.status_code == 410
        assert d.case()["refund_count"] == 0


def test_competing_approvals_and_response_loss(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = prepare(d)
        service = app.state.case
        session = d.sessions[Role.CUSTOMER]
        both = Barrier(2)
        commands = [Confirm(event_id=d.event(), offer_id=offered["offer_id"], intent="explicit_choice", choice=choice)
                    for choice in ("OMIT_STARTER", "CANCEL_ALL")]

        def settle(cmd):
            both.wait(timeout=4)
            return service.command(session, "manual", Tool.CONFIRM_CHOICE, cmd)["receipt"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(settle, commands)
        assert a == b
        assert a["choice"] in ("OMIT_STARTER", "CANCEL_ALL")
        retry = service.command(session, "manual", Tool.CONFIRM_CHOICE, commands[0])
        assert retry["receipt"] == a
        assert d.case()["refund_count"] == 1
        d.tool("save_fact", Role.RESTAURANT, field="full_wait", value="90")
        assert d.case()["receipt"] == a and d.case()["timeline"][0]["kind"] == "late_review_note"


def test_partial_database_failure_rolls_back(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = prepare(d)
        svc = app.state.case
        with svc.store.transaction(write=True) as db:
            db.execute("""CREATE TRIGGER fake_refund_failure BEFORE INSERT ON refunds
                          BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        cmd = Confirm(event_id=d.event(), offer_id=offered["offer_id"], intent="explicit_choice", choice="OMIT_STARTER")
        with pytest.raises(sqlite3.IntegrityError):
            svc.command(d.sessions[Role.CUSTOMER], "manual", Tool.CONFIRM_CHOICE, cmd)
        case = d.case()
        assert len(case["current_items"]) == 3 and case["receipt"] is None and case["refund_count"] == 0
        assert not any(e["kind"] == "checking" for e in case["timeline"])
        with svc.store.transaction(write=True) as db:
            db.execute("DROP TRIGGER fake_refund_failure")
        assert svc.command(d.sessions[Role.CUSTOMER], "manual", Tool.CONFIRM_CHOICE, cmd)["receipt"]["refund_paise"] == 18000


def test_invalid_total_blocks_commit(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = prepare(d)
        with app.state.case.store.transaction(write=True) as db:
            db.execute("UPDATE orders SET total=1")
        result = d.choose(offered["offer_id"], "OMIT_STARTER")
        assert result["reason_codes"] == ["AMOUNT_MISMATCH"]
        assert d.case()["refund_count"] == 0


def test_sequential_unseeded_role_reports(app):
    with TestClient(app) as client:
        d = Driver(client)
        d.tool("save_fact", field="deadline_in_minutes", value="15")
        d.tool("save_fact", field="verify_deadline", value="13:00")
        d.tool("save_fact", field="must_have", value="biryani")
        d.tool("save_fact", field="allow_omit", value="starter")
        d.demo("advance")
        assert d.case()["facts"] and not d.case()["partners_seeded"]
        assert d.tool("save_fact", Role.RESTAURANT, field="bootstrap", value="")["missing_fields"][0] == "full_wait"
        for field, value in {"full_wait": "20", "partial_wait": "0", "removable": "true", "packed": "biryani,lime_soda",
                             "pickup": "NOT_COLLECTED"}.items():
            assert d.tool("save_fact", Role.RESTAURANT, field=field, value=value)["status"] == "SAVED"
        for field, value in {"safe": "true", "arrival_wait": "0", "travel_minutes": "8", "pickup": "NOT_COLLECTED"}.items():
            assert d.tool("save_fact", Role.RIDER, field=field, value=value)["status"] == "SAVED"
        quote = d.tool("get_options", mode="present")
        assert d.choose(quote["offer_id"], "OMIT_STARTER")["receipt"]["eta_label"] == "12:56 PM"
        assert "biryani" in d.tool("save_fact", Role.RESTAURANT, field="bootstrap", value="")["instruction"]
        result = d.tool("save_fact", Role.RIDER, field="bootstrap", value="")
        assert result["status"] == "RESOLVED" and "rupee" not in result["instruction"]
