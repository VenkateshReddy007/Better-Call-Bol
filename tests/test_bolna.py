import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.app.api import Settings, create_app
from backend.app.bolna import Bolna, LEGACY_MINT_URL, MINT_URL
from backend.app.domain import Role
from scripts.configure_bolna import generate

ASSETS = Path(__file__).resolve().parents[1] / "bolna"
SIP_SESSION = json.loads((ASSETS / "examples/session-response.json").read_text(encoding="utf-8"))
TOOLS = json.loads((ASSETS / "examples/tools.json").read_text(encoding="utf-8"))


@pytest.fixture
def live_stub(tmp_path):
    seen = []
    settings = Settings(database=tmp_path / "case.sqlite3", live=True, api_key="fixture-provider-key",
                        agents={role: f"fixture-{role}" for role in Role},
                        tool_secrets={role: f"fixture-{role}-agent-secret-token-unique" for role in Role},
                        public_base="https://tools.example.invalid")

    def upstream(request):
        seen.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
        return httpx.Response(200, json={**SIP_SESSION, "agent_id": seen[-1][2]["agent_id"], "internal": "private"})

    with httpx.Client(transport=httpx.MockTransport(upstream)) as transport:
        app = create_app(settings, provider=Bolna(settings.api_key, transport))
        with TestClient(app) as operator:
            assert operator.post("/api/operator/local").is_success
            with TestClient(create_app(settings, service=app.state.case, tools_only=True)) as tools:
                yield operator, tools, settings, seen


def bridge(operator, role="customer", language="en"):
    response = operator.post(f"/api/bolna/session/{role}", json={"language": language})
    assert response.is_success, response.text
    return response.json()


def headers(settings, role):
    return {"Authorization": f"Bearer {settings.tool_secrets[role]}"}


@pytest.mark.parametrize("role", list(Role))
def test_copyable_schemas_through_actual_tool_adapter(live_stub, role):
    operator, tools, settings, seen = live_stub
    minted = bridge(operator, role, "hi" if role == Role.CUSTOMER else "en")
    assert minted["session"] == {**SIP_SESSION, "agent_id": settings.agents[role]}
    url, auth, payload = seen[-1]
    assert url == MINT_URL and auth == "Bearer fixture-provider-key"
    welcome = ASSETS / role / ("welcome-hi.txt" if role == Role.CUSTOMER else "welcome.txt")
    assert payload["user_data"] == {
        "case_session": minted["correlation"], "order_reference": "BOL-104", "demo": True,
        "case_welcome": welcome.read_text(encoding="utf-8").strip(),
    }
    assert "agent_data" not in payload if role != Role.CUSTOMER else payload["agent_data"] == {"language": "hi"}
    current_offer = None
    for name, fixture in TOOLS[role].items():
        schema = json.loads((ASSETS / role / f"tools/{name}.json").read_text(encoding="utf-8"))
        body = {**fixture["request"], "case_session": minted["correlation"]}
        if body.get("offer_id") == "<spoken-offer>":
            body["offer_id"] = current_offer
        assert schema["key"] == "custom_task" and schema["value"]["method"] == "POST"
        assert set(schema["parameters"]["required"]) == set(schema["value"]["param"]) == set(body)
        for field, specifier in schema["value"]["param"].items():
            suffix = "i" if schema["parameters"]["properties"][field]["type"] == "integer" else "s"
            assert specifier == f"%({field}){suffix}"
        result = tools.post(f"/tools/{name}", headers=headers(settings, role), json=body)
        assert result.is_success, result.text
        assert fixture["response_subset"].items() <= result.json().items()
        current_offer = result.json().get("offer_id")
    projection = operator.get("/api/case").json()
    assert any(fact["role"] == role and fact["source"] == "voice" for fact in projection["facts"])
    assert "fixture-single-use-password" not in json.dumps(projection)
    assert "case_session" not in json.dumps(projection)


def test_role_auth_sequence_deduplication_reset_and_privacy(live_stub):
    operator, tools, settings, _ = live_stub
    customer = bridge(operator)["correlation"]
    chef = bridge(operator, "restaurant")["correlation"]
    auth = headers(settings, Role.RESTAURANT)
    body = {"case_session": chef, "event_id": "r2", "sequence": 2, "field": "full_wait", "value": "20"}
    assert tools.get("/healthz").json() == {"status": "ok"}
    assert tools.get("/").status_code == tools.get("/api/case").status_code == 404
    assert tools.post("/api/operator/local").status_code == 404
    assert tools.post("/tools/save_fact", json=body).status_code == 401
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "role": "customer"}).status_code == 422
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "case_session": customer}).status_code == 403
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "case_session": "x" * 24}).status_code == 403
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "field": "deadline_local"}).status_code == 403
    assert tools.post("/tools/get_options", headers=auth, json={
        "case_session": chef, "event_id": "a2", "sequence": 2, "mode": "present",
    }).status_code == 403
    assert tools.post("/tools/confirm_choice", headers=auth, json={
        "case_session": chef, "event_id": "a2", "sequence": 2,
        "offer_id": "z" * 24, "choice": "CANCEL_ALL", "intent": "explicit_choice",
    }).status_code == 403
    accepted = tools.post("/tools/save_fact", headers=auth, json=body)
    assert accepted.status_code == 200
    assert tools.post("/tools/save_fact", headers=auth, json=body).json() == accepted.json()
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "value": "90"}).json()["reason"] == "EVENT_ID_REUSED"
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "event_id": "r1", "sequence": 1}).json()["reason"] == "OUT_OF_ORDER"
    assert tools.post("/tools/save_fact", headers=auth, json={**body, "event_id": "r3", "sequence": 3, "transcript": "private"}).status_code == 422
    assert "private" not in operator.get("/api/case").text
    run = operator.get("/api/case").json()["run_id"]
    assert operator.post("/api/demo/reset", json={"run_id": run, "event_id": "reset", "action": "reset"}).is_success
    assert tools.post("/tools/save_fact", headers=auth, json=body).status_code == 410


def test_resume_after_drop_receipt_bound_to_session_and_tamper(live_stub):
    operator, tools, settings, _ = live_stub
    auth = headers(settings, Role.CUSTOMER)
    correlation = bridge(operator)["correlation"]
    base = {"case_session": correlation}
    original = tools.post("/tools/get_options", headers=auth, json={
        **base, "event_id": "e1", "sequence": 1, "mode": "immediate_cancel",
    }).json()["offer_id"]
    assert operator.post("/api/bolna/end", json={"correlation": correlation}).is_success
    command = {"event_id": "e2", "sequence": 2, "offer_id": original, "choice": "CANCEL_ALL", "intent": "explicit_choice"}
    assert tools.post("/tools/confirm_choice", headers=auth, json={**base, **command}).status_code == 410
    base["case_session"] = bridge(operator)["correlation"]
    assert tools.post("/tools/confirm_choice", headers=auth, json={**base, **command}).status_code == 404
    bootstrap = tools.post("/tools/save_fact", headers=auth, json={**base, "event_id": "b1", "field": "bootstrap", "value": ""})
    assert bootstrap.json()["status"] == "BOOTSTRAP" and "offer_id" not in bootstrap.json()
    new = tools.post("/tools/get_options", headers=auth, json={
        **base, "event_id": "e1", "sequence": 1, "mode": "immediate_cancel",
    }).json()["offer_id"]
    command["offer_id"] = new
    assert tools.post("/tools/confirm_choice", headers=auth, json={**base, **command, "refund_paise": 100000}).status_code == 422
    assert operator.get("/api/case").json()["refund_count"] == 0
    assert tools.post("/tools/confirm_choice", headers=auth, json={**base, **command}).json()["status"] == "RESOLVED"
    rider = bridge(operator, "rider")["correlation"]
    limited = tools.post("/tools/save_fact", headers=headers(settings, Role.RIDER),
                         json={"case_session": rider, "event_id": "b1", "field": "bootstrap", "value": ""}).json()
    assert limited["status"] == "RESOLVED" and "receipt" not in limited
    assert "480" not in limited["spoken_text"]


def test_sessions_mint_only_by_protected_gesture_and_no_cors(live_stub):
    operator, _, _, seen = live_stub
    response = operator.post("/api/bolna/session/customer", json={"language": "en", "agent_id": "other"})
    assert response.status_code == 422
    response = operator.post("/api/bolna/session/customer", json={"language": "en"}, headers={"Origin": "https://evil.test"})
    assert response.status_code == 403 and "access-control-allow-origin" not in response.headers
    assert seen == []


def test_graph_node_sync_preserves_the_spoken_offer_and_rejects_old_sequences(live_stub):
    operator, tools, settings, _ = live_stub
    auth = headers(settings, Role.CUSTOMER)
    base = {"case_session": bridge(operator)["correlation"]}
    quote = tools.post("/tools/get_options", headers=auth, json={
        **base, "event_id": "e2", "sequence": 2, "mode": "immediate_cancel",
    }).json()
    assert (quote["next_event_id"], quote["next_sequence"]) == ("e3", 3)
    decision = {**base, "offer_id": quote["offer_id"], "choice": "CANCEL_ALL", "intent": "explicit_choice"}
    stale = tools.post("/tools/confirm_choice", headers=auth, json={**decision, "event_id": "old", "sequence": 2})
    assert stale.status_code == 409
    assert stale.json()["reason"] == "OUT_OF_ORDER"
    sync = tools.post("/tools/save_fact", headers=auth, json={
        **base, "event_id": "sync", "sequence": 1, "field": "bootstrap", "value": "",
    }).json()
    assert (sync["next_event_id"], sync["next_sequence"], sync["spoken_offer_id"]) == ("e3", 3, quote["offer_id"])
    assert operator.get("/api/case").json()["refund_count"] == 0
    result = tools.post("/tools/confirm_choice", headers=auth, json={
        **decision, "event_id": sync["next_event_id"], "sequence": sync["next_sequence"],
    }).json()
    assert result["status"] == "RESOLVED"
    assert result["receipt"]["refund_paise"] == 48000
    another = tools.post("/tools/save_fact", headers=auth, json={
        "case_session": bridge(operator)["correlation"], "event_id": "sync", "sequence": 1,
        "field": "bootstrap", "value": "",
    }).json()
    assert another["next_sequence"] == 1 and "spoken_offer_id" not in another


def test_voice_deadline_affirmation_requires_a_matching_session_readback(live_stub):
    operator, tools, settings, _ = live_stub
    auth = headers(settings, Role.CUSTOMER)
    session = bridge(operator)["correlation"]

    def save(field, value, sequence, correlation=session):
        return tools.post("/tools/save_fact", headers=auth, json={
            "case_session": correlation, "event_id": f"e{sequence}", "sequence": sequence,
            "field": field, "value": value,
        }).json()

    assert save("verify_deadline", "true", 1)["status"] == "NEEDS_CLARIFICATION"
    assert save("deadline_in_minutes", "15", 2)["status"] == "NEEDS_READBACK"
    assert save("verify_deadline", "true", 3)["status"] == "SAVED"
    assert operator.get("/api/case").json()["deadline_confirmed"] is True

    other = bridge(operator)["correlation"]
    assert save("verify_deadline", "true", 1, other)["status"] == "NEEDS_CLARIFICATION"


def test_documented_endpoint_compatibility():
    seen = []

    def upstream(request):
        seen.append(str(request.url))
        return httpx.Response(404) if len(seen) == 1 else httpx.Response(200, json=SIP_SESSION)

    with httpx.Client(transport=httpx.MockTransport(upstream)) as transport:
        assert Bolna("fixture", transport).mint(SIP_SESSION["agent_id"], "opaque", "en") == SIP_SESSION
    assert seen == [MINT_URL, LEGACY_MINT_URL]


def test_offline_graph_and_workflow_generator(tmp_path):
    keys = {role: f"fixture-{role}-unique-key-for-generation" for role in Role}
    generate("https://bol-tools.example.test", keys, tmp_path)
    for role in Role:
        payload = json.loads((tmp_path / role / "graph-agent.json").read_text(encoding="utf-8"))
        config = payload["agent_config"]["tasks"][0]["tools_config"]
        graph = config["llm_agent"]["llm_config"]
        ids = {node["id"] for node in graph["nodes"]}
        assert graph["current_node_id"] in ids
        assert all(edge["to_node_id"] in ids for node in graph["nodes"] for edge in node["edges"])
        assert set(config["api_tools"]["tools_params"]) == set(TOOLS[role])
        for value in config["api_tools"]["tools_params"].values():
            assert value["api_token"] == f"Bearer {keys[role]}"
            assert value["url"].startswith("https://bol-tools.example.test/tools/")
        assert ("multilingual_config" in config) == (role == Role.CUSTOMER)
        simple = json.loads((tmp_path / role / "agent.json").read_text(encoding="utf-8"))
        assert simple["agent_config"]["tasks"][0]["tools_config"]["llm_agent"]["agent_type"] == "simple_llm_agent"
    workflow = json.loads((tmp_path / "workflow-preflight.json").read_text(encoding="utf-8"))
    nodes = {node["id"]: node for node in workflow["nodes"]}
    assert nodes[workflow["entry_node_id"]]["type"] == "start"
    assert nodes[workflow["on_no_match"]]["type"] == "end"
    assert all(case["then"]["to"] in nodes for node in nodes.values() for case in node.get("cases", []))
    assert all(node["type"] != "agent" for node in nodes.values())
    assert not any(key in json.dumps(workflow) for key in keys.values())
