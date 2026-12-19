from itertools import count

from fastapi.testclient import TestClient
import pytest

from backend.app.api import Settings, create_app
from backend.app.domain import Role


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(database=tmp_path / "case.sqlite3"))


class Driver:
    def __init__(self, client):
        self.client = client
        self.ids = count()
        self.sessions = {}
        assert client.post("/api/operator/local").is_success

    def demo(self, action, **kw):
        response = self.client.post(f"/api/demo/{action}", json={
            "action": action, "event_id": self.event(), "run_id": self.case()["run_id"], **kw,
        })
        assert response.is_success, response.text
        return response.json()

    def event(self):
        return f"e-{next(self.ids)}"

    def tool(self, tool, role=Role.CUSTOMER, **kw):
        if role not in self.sessions:
            self.sessions[role] = self.client.post("/api/manual/session", json={"role": role}).json()["session"]
        response = self.client.post("/api/manual", json={
            "tool": tool, "session": self.sessions[role], "command": {"event_id": self.event(), **kw},
        })
        assert response.is_success, response.text
        return response.json()

    def case(self):
        return self.client.get("/api/case").json()

    def guide(self):
        assert self.tool("save_fact", field="deadline_in_minutes", value="15")["deadline_local"] == "13:00"
        self.tool("save_fact", field="verify_deadline", value="13:00")
        self.tool("save_fact", field="must_have", value="biryani")
        self.tool("save_fact", field="allow_omit", value="starter")
        self.demo("seed-partners")
        return self.tool("get_options", mode="present")

    def choose(self, offer_id, choice, **kw):
        return self.tool("confirm_choice", offer_id=offer_id, choice=choice, intent="explicit_choice", **kw)


def test_startup_and_manual_deadline(app):
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/api/case").json()["demo_time"] == "12:45 PM"
        assert client.post("/api/manual/session", json={"role": "customer"}).status_code == 401
        d = Driver(client)
        result = d.tool("save_fact", field="deadline_in_minutes", value="15")
        assert result["status"] == "NEEDS_READBACK"
        assert d.case()["deadline"] == "1:00 PM"


def test_keep_biryani(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = d.guide()
        assert offered["status"] == "AWAITING_CONFIRMATION"
        assert d.case()["full_eta"] == "1:16 PM"
        assert d.case()["partial_eta"] == "12:56 PM"
        receipt = d.choose(offered["offer_id"], "OMIT_STARTER")["receipt"]
        assert (receipt["refund_paise"], receipt["retained_paise"]) == (18000, 30000)
        assert receipt["kept"] == ["biryani", "lime_soda"]
        assert d.choose(offered["offer_id"], "OMIT_STARTER")["receipt"] == receipt
        assert d.case()["refund_count"] == 1


def test_delay_retires_offer_and_requires_fresh_consent(app):
    with TestClient(app) as client:
        d = Driver(client)
        offered = d.guide()
        d.demo("delay")
        state = d.case()
        assert state["partial_eta"] == "1:07 PM"
        assert state["offers"][0]["reason"] == "ETA_CROSSED_CUTOFF"
        result = d.choose(offered["offer_id"], "OMIT_STARTER")
        assert result["status"] == "REQUOTE_REQUIRED"
        assert "1:07 PM" in result["spoken_text"]
        state = d.case()
        assert state["refund_count"] == 0
        assert len(state["current_items"]) == 3
        result = d.choose(result["new_offer_id"], "CANCEL_ALL")
        assert result["receipt"]["refund_paise"] == 48000
        assert d.case()["refund_count"] == 1
