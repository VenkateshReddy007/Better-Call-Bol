import json
import logging
import os
import secrets
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .bolna import Bolna, public_https
from .contracts import Demo, INPUTS, Login, Manual, RoleSession, Tool, VoiceEnd, VoiceStart
from .domain import Role
from .logging_context import request_id
from .service import CaseError, CaseService
from .storage import Store

ROOT = Path(__file__).resolve().parents[2]
COOKIE = "bol_operator"
OPERATOR_SECONDS = 60 * 60 * 8
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "testclient")
LOG = logging.getLogger("uvicorn.error.bol.api")
DEFAULT_ORIGINS = ("http://127.0.0.1:8000", "http://localhost:8000",
                   "http://127.0.0.1:5173", "http://localhost:5173")


@dataclass
class Settings:
    database: Path
    presenter_token: str = ""
    api_key: str = ""
    agents: dict[Role, str] = field(default_factory=dict)
    tool_secrets: dict[Role, str] = field(default_factory=dict)
    public_base: str = ""
    live: bool = False
    origins: tuple[str, ...] = DEFAULT_ORIGINS

    @classmethod
    def from_env(cls):
        load_dotenv(ROOT / ".env")
        origins = os.getenv("ALLOWED_ORIGINS", "")
        return cls(
            database=Path(os.getenv("DATABASE_PATH", str(ROOT / ".local" / "case.sqlite3"))),
            presenter_token=os.getenv("PRESENTER_TOKEN", ""), api_key=os.getenv("BOLNA_API_KEY", ""),
            agents={r: os.getenv(f"BOLNA_{r.upper()}_AGENT_ID", "") for r in Role},
            tool_secrets={r: os.getenv(f"TOOL_SECRET_{r.upper()}", "") for r in Role},
            public_base=os.getenv("PUBLIC_TOOL_BASE_URL", ""), live=os.getenv("BOLNA_MODE") == "live",
            origins=tuple(value.strip() for value in origins.split(",") if value.strip()) if origins else DEFAULT_ORIGINS,
        )

    def valid_tool_secrets(self):
        keys = [key for key in self.tool_secrets.values() if key]
        return bool(keys) and min(map(len, keys)) >= 24 and len(set(keys)) == len(keys)

    def voice_enabled(self, role):
        agent_ids = [v for v in self.agents.values() if v]
        return bool(self.live and self.api_key and self.agents.get(role) and len(set(agent_ids)) == len(agent_ids)
                    and self.tool_secrets.get(role) and self.valid_tool_secrets() and public_https(self.public_base))


class OperatorSessions:
    def __init__(self):
        self.sessions: dict[str, float] = {}
        self.lock = Lock()

    def create(self):
        with self.lock:
            now = monotonic()
            self.sessions = {key: expires for key, expires in self.sessions.items() if expires > now}
            if len(self.sessions) >= 128:
                raise CaseError("OPERATOR_SESSION_LIMIT", 429)
            token = secrets.token_urlsafe(32)
            self.sessions[token] = now + OPERATOR_SECONDS
            return token

    def valid(self, token):
        with self.lock:
            return bool(token and self.sessions.get(token, 0) > monotonic())

    def close(self, token):
        with self.lock:
            self.sessions.pop(token, None)


def safe_error(code, status=409):
    messages = {
        "OPERATOR_REQUIRED": "Unlock the presenter controls first.",
        "VOICE_NOT_CONFIGURED": "Live voice needs Bolna configuration. Manual role controls are available.",
        "VOICE_MINT_FAILED": "Bolna could not start this call. Check the agent setup and try again.",
        "SESSION_CLOSED": "This role session has ended. Resume to continue.",
        "OUT_OF_ORDER": "That update arrived after a later turn. Ask for the current fact again.",
        "VALIDATION_ERROR": "The command has missing or invalid fields.",
    }
    return JSONResponse({"status": "ERROR", "reason": code,
                         "spoken_text": messages.get(code, "I could not verify that request.")}, status_code=status)


def create_app(settings=None, *, service=None, provider=None, tools_only=False):
    settings = settings or Settings.from_env()
    case = service or CaseService(Store(settings.database))
    provider = provider or Bolna(settings.api_key)
    operator = OperatorSessions()
    app = FastAPI(title="Better Call BOL", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.case = case
    if not tools_only:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])

    @app.middleware("http")
    async def request_context(request, call_next):
        identifier = uuid4().hex
        if request.method == "POST" and (request.headers.get("content-length", "").isdigit()
                                       and int(request.headers["content-length"]) > 12000):
            return safe_error("REQUEST_TOO_LARGE", 413)
        token = request_id.set(identifier)
        try:
            response = await call_next(request)
        finally:
            request_id.reset(token)
        response.headers["X-Request-ID"] = identifier
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if not request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-store"
        if request.method != "GET":
            LOG.info("request_id=%s route=%s status=%s", identifier,
                     getattr(request.scope.get("route"), "path", "unmatched"), response.status_code)
        return response

    @app.exception_handler(CaseError)
    async def case_error(_request, error):
        LOG.info("request_id=%s outcome=%s", request_id.get(), error.code)
        return safe_error(error.code, error.status)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def validation_error(_request, _error):
        return safe_error("VALIDATION_ERROR", 422)

    @app.exception_handler(sqlite3.DatabaseError)
    async def storage_error(_request, error):
        LOG.warning("sqlite outcome=failed type=%s", type(error).__name__)
        return safe_error("STORAGE_UNAVAILABLE", 503)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.post("/tools/{tool}")
    async def provider_tool(tool: Tool, request: Request):
        auth = request.headers.get("authorization", "")
        role = None
        if settings.valid_tool_secrets() and auth.startswith("Bearer "):
            role = next((r for r, key in settings.tool_secrets.items()
                         if key and secrets.compare_digest(auth[7:].encode(), key.encode())), None)
        if role is None:
            raise CaseError("TOOL_AUTH_REQUIRED", 401)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 12000:
                raise CaseError("REQUEST_TOO_LARGE", 413)
            raw.extend(chunk)
        try:
            payload = json.loads(raw)
        except ValueError as error:
            raise CaseError("VALIDATION_ERROR", 422) from error
        if not isinstance(payload, dict):
            raise CaseError("VALIDATION_ERROR", 422)
        correlation = payload.pop("case_session", None)
        if not isinstance(correlation, str) or not 16 <= len(correlation) <= 100:
            raise CaseError("CORRELATION_REQUIRED", 403)
        # Bolna's flat param mapping may serialize numeric and Boolean placeholders as strings.
        if isinstance(payload.get("sequence"), str) and payload["sequence"].isascii() and payload["sequence"].isdecimal() and len(payload["sequence"]) <= 6:
            payload["sequence"] = int(payload["sequence"])
        for name in ("offer_id", "choice"):
            if payload.get(name) == "none":
                payload.pop(name)
        if tool == Tool.SAVE_FACT and payload.get("correction") in ("true", "false"):
            payload["correction"] = payload["correction"] == "true"
        command = INPUTS[tool].model_validate(payload)
        return await run_in_threadpool(case.command, correlation, "voice", tool, command, role)

    if tools_only:
        return app

    def origin_guard(request):
        origin = request.headers.get("origin")
        same_origin = f"{request.url.scheme}://{request.url.netloc}"
        if origin is not None and origin != same_origin and origin not in settings.origins:
            raise CaseError("ORIGIN_FORBIDDEN", 403)
        if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
            raise CaseError("ORIGIN_FORBIDDEN", 403)

    def require_operator(request):
        origin_guard(request)
        if not operator.valid(request.cookies.get(COOKIE)):
            raise CaseError("OPERATOR_REQUIRED", 401)

    def operator_reply(request):
        response = JSONResponse({"status": "OK"})
        response.set_cookie(COOKIE, operator.create(), httponly=True, samesite="strict",
                            secure=request.url.scheme == "https", max_age=OPERATOR_SECONDS, path="/api")
        return response

    @app.get("/api/operator")
    def operator_status(request: Request):
        return {
            "unlocked": operator.valid(request.cookies.get(COOKIE)), "token_required": bool(settings.presenter_token),
            "voice": {role: settings.voice_enabled(role) for role in Role},
        }

    @app.post("/api/operator/local")
    def local_operator(request: Request):
        origin_guard(request)
        if settings.presenter_token or request.client is None or request.client.host not in LOCAL_HOSTS:
            raise CaseError("OPERATOR_TOKEN_REQUIRED", 403)
        return operator_reply(request)

    @app.post("/api/operator/login")
    def login(request: Request, command: Login):
        origin_guard(request)
        if not settings.presenter_token or not secrets.compare_digest(command.token.encode(), settings.presenter_token.encode()):
            raise CaseError("OPERATOR_REQUIRED", 401)
        return operator_reply(request)

    @app.post("/api/operator/lock")
    def lock(request: Request):
        require_operator(request)
        operator.close(request.cookies.get(COOKIE))
        response = JSONResponse({"status": "OK"})
        response.delete_cookie(COOKIE, path="/api")
        return response

    @app.get("/api/case")
    def get_case():
        return case.projection()

    @app.post("/api/demo/{action}")
    def demo(action: str, request: Request, cmd: Demo):
        require_operator(request)
        if action != cmd.action:
            raise CaseError("ACTION_MISMATCH", 422)
        return case.presenter(cmd)

    @app.post("/api/manual/session")
    def manual_session(request: Request, cmd: RoleSession):
        require_operator(request)
        return {"session": case.new_session(cmd.role, "manual", fresh=cmd.fresh)}

    @app.post("/api/manual")
    def manual(request: Request, cmd: Manual):
        require_operator(request)
        return case.command(cmd.session, "manual", cmd.tool, INPUTS[cmd.tool].model_validate(cmd.command))

    @app.post("/api/bolna/session/{role}")
    def voice_session(role: Role, request: Request, cmd: VoiceStart):
        require_operator(request)
        if (role != Role.CUSTOMER and cmd.language != "en") or not settings.voice_enabled(role):
            raise CaseError("VOICE_NOT_CONFIGURED", 503)
        correlation = case.new_session(role, "voice", fresh=True, language=cmd.language)
        try:
            welcome_file = "welcome-hi.txt" if cmd.language == "hi" else "welcome.txt"
            welcome = (ROOT / "bolna" / role / welcome_file).read_text(encoding="utf-8").strip()
            session = provider.mint(settings.agents[role], correlation, cmd.language, welcome=welcome)
        except CaseError:
            case.close_voice(correlation)
            raise
        return {"session": session, "correlation": correlation}

    @app.post("/api/bolna/end")
    def voice_end(request: Request, cmd: VoiceEnd):
        require_operator(request)
        case.close_voice(cmd.correlation)
        return {"status": "OK"}

    dist = ROOT / "frontend" / "dist"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/")
    @app.get("/projector")
    def web():
        if (dist / "index.html").is_file():
            return FileResponse(dist / "index.html")
        return JSONResponse({"status": "frontend_build_required", "command": "python scripts/start.py"}, status_code=503)

    return app


def create_tool_app():
    return create_app(tools_only=True)
