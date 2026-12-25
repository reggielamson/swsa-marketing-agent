import asyncio
import json
import logging
from contextlib import asynccontextmanager, closing
from functools import lru_cache
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Query, Request, Response

from app import db, gateway, users, whatsapp
from app.config import Settings, get_settings

log = logging.getLogger("agent")


@lru_cache
def _load_users(path: str) -> dict[str, users.User]:
    return users.load_users(path)


def get_users(settings: Settings = Depends(get_settings)) -> dict[str, users.User]:
    return _load_users(settings.users_file)


def get_wa(settings: Settings = Depends(get_settings)) -> whatsapp.WhatsAppClient:
    return whatsapp.WhatsAppClient(settings)


async def _cleanup_loop(settings: Settings) -> None:
    while True:
        try:
            with closing(db.connect(settings.database_path)) as conn:
                result = db.cleanup(conn, settings.message_retention_days)
            log.info("cleanup: %s", result)
        except Exception:
            log.exception("cleanup failed")
        await asyncio.sleep(24 * 3600)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    db.init(settings.database_path)
    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)
    _load_users(settings.users_file)  # fail fast on a missing/invalid allowlist
    task = asyncio.create_task(_cleanup_loop(settings))
    yield
    task.cancel()


app = FastAPI(title="SWSA marketing agent", lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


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
                background.add_task(gateway.handle_message, settings, wa, allowed, msg)
    return Response(status_code=200)
