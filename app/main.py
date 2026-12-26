import asyncio
import json
import logging
from contextlib import asynccontextmanager, closing
from functools import lru_cache
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Query, Request, Response

from app import actions, db, gateway, site_ops, users, whatsapp
from app.agent import Agent, AnthropicLLM
from app.buffer import BufferClient
from app.config import Settings, get_settings
from app.github import GitHubClient
from app.handler import make_handler
from app.site_git import SiteRepo

log = logging.getLogger("agent")


@lru_cache
def _load_users(path: str) -> dict[str, users.User]:
    return users.load_users(path)


def get_users(settings: Settings = Depends(get_settings)) -> dict[str, users.User]:
    return _load_users(settings.users_file)


def get_wa(settings: Settings = Depends(get_settings)) -> whatsapp.WhatsAppClient:
    return whatsapp.WhatsAppClient(settings)


def build_site_services(settings: Settings):
    """(SiteRepo, GitHubClient) when website changes are configured, else (None, None)."""
    if not settings.site_enabled:
        return None, None
    return SiteRepo(settings), GitHubClient(settings)


@lru_cache
def _build_handler():
    """The real handler (agent + Buffer), or the M2 echo stub if no Anthropic key is set."""
    settings = get_settings()
    if not settings.anthropic_api_key:
        log.warning("ANTHROPIC_API_KEY is not set: running the echo stub, no agent")
        return gateway.stub_handler
    voice = ""
    path = Path(settings.brand_voice_file)
    if path.is_file():
        voice = path.read_text()
    else:
        log.warning("brand voice file not found: %s", path)
    if not settings.buffer_api_key:
        log.warning("BUFFER_API_KEY is not set: approvals will fail")
    site, github = build_site_services(settings)
    if site:
        log.info(
            "site enabled: repo=%s staging=%s", settings.github_repo, settings.github_staging_branch
        )
    else:
        log.warning("GITHUB_REPO/GITHUB_TOKEN not set: website changes are disabled")
    agent = Agent(settings, AnthropicLLM(settings), voice, site=site)
    mode = "DRAFTS only" if settings.buffer_save_to_draft else "LIVE posting"
    log.info("agent enabled: model=%s, Buffer mode=%s", settings.claude_model, mode)
    return make_handler(agent, BufferClient(settings), site=site, github=github)


def get_handler():
    return _build_handler()


async def _cleanup_loop(settings: Settings) -> None:
    while True:
        try:
            with closing(db.connect(settings.database_path)) as conn:
                expired = actions.expire_stale(conn)
                result = db.cleanup(conn, settings.message_retention_days)
                result["site_proposals_deleted"] = site_ops.cleanup_proposals(
                    settings, max_age_hours=settings.approval_ttl_hours * 2
                )
            log.info("maintenance: expired=%s %s", expired, result)
        except Exception:
            log.exception("maintenance failed")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    # httpx logs full request URLs at INFO, including short-lived signed media URLs.
    for noisy in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    db.init(settings.database_path)
    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)
    _load_users(settings.users_file)  # fail fast on a missing/invalid allowlist
    _build_handler()  # log agent/Buffer mode at startup
    task = asyncio.create_task(_cleanup_loop(settings))
    yield
    task.cancel()


app = FastAPI(title="SWSA marketing agent", lifespan=lifespan)


@app.api_route("/healthz", methods=["GET", "HEAD"])  # uptime monitors often use HEAD
def healthz(settings: Settings = Depends(get_settings)) -> Response:
    """Liveness plus a database check, for the container healthcheck and the uptime monitor."""
    try:
        with closing(db.connect(settings.database_path)) as conn:
            conn.execute("SELECT 1 FROM users LIMIT 1")
    except Exception:
        log.exception("healthz: database check failed")
        return Response('{"ok":false}', status_code=503, media_type="application/json")
    return Response('{"ok":true}', media_type="application/json")


@app.get("/webhook")
def verify(
    mode: str | None = Query(None, alias="hub.mode"),
    token: str | None = Query(None, alias="hub.verify_token"),
    challenge: str | None = Query(None, alias="hub.challenge"),
    settings: Settings = Depends(get_settings),
) -> Response:
    if mode == "subscribe" and token == settings.whatsapp_verify_token and challenge:
        return Response(challenge, media_type="text/plain")
    return Response(status_code=403)


@app.post("/webhook")
async def receive(
    request: Request,
    background: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    allowed: dict[str, users.User] = Depends(get_users),
    wa=Depends(get_wa),
    handler=Depends(get_handler),
) -> Response:
    body = await request.body()
    if not whatsapp.verify_signature(
        settings.whatsapp_app_secret, body, request.headers.get("X-Hub-Signature-256")
    ):
        return Response(status_code=403)
    try:
        payload = json.loads(body)
    except ValueError:
        return Response(status_code=200)

    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for status in value.get("statuses", []):
                if status.get("status") == "failed":
                    log.warning("delivery failed id=%s", status.get("id"))
            for msg in value.get("messages", []):
                background.add_task(gateway.handle_message, settings, wa, allowed, msg, handler)
    return Response(status_code=200)
