from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from .domain import ORDER
from .service import CaseError

MINT_URL = "https://api.bolna.ai/web-call/session"
LEGACY_MINT_URL = "https://api.bolna.ai/web-call/freeswitch-session"


class IceServer(BaseModel):
    urls: str | list[str]
    username: str | None = None
    credential: str | None = None


class ProviderSession(BaseModel):
    run_id: str
    agent_id: str
    sip_username: str
    sip_password: str
    sip_domain: str
    wss_url: str
    sip_register: bool
    expires_in: int = Field(gt=0)
    ice_servers: list[IceServer]


def public_https(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return bool(parsed.scheme == "https" and parsed.hostname and parsed.hostname not in {"localhost", "127.0.0.1"}
                and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
                and parsed.path in {"", "/"})


@dataclass
class Bolna:
    api_key: str
    client: httpx.Client | None = None

    def mint(self, agent: str, correlation: str, language: Literal["en", "hi"], *, welcome: str | None = None):
        payload = {
            "agent_id": agent,
            "user_data": {"case_session": correlation, "order_reference": ORDER, "demo": True},
        }
        if welcome:
            payload["user_data"]["case_welcome"] = welcome
        if language == "hi":
            payload["agent_data"] = {"language": "hi"}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        own_client = self.client is None
        client = self.client if self.client is not None else httpx.Client(timeout=9)
        try:
            response = client.post(MINT_URL, headers=headers, json=payload)
            if response.status_code in (404, 405):
                response = client.post(LEGACY_MINT_URL, headers=headers, json=payload)
            if response.status_code == 429:
                raise CaseError("VOICE_AT_CAPACITY", 503)
            response.raise_for_status()
            session = ProviderSession.model_validate(response.json())
            if session.agent_id != agent or urlsplit(session.wss_url).scheme != "wss":
                raise CaseError("VOICE_BAD_RESPONSE", 502)
            return session.model_dump(exclude_none=True)
        except (httpx.HTTPError, ValueError, ValidationError) as error:
            raise CaseError("VOICE_MINT_FAILED", 502) from error
        finally:
            if own_client:
                client.close()
