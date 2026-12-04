import json
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, Query, Request, Response

from app import whatsapp
from app.config import Settings, get_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.basicConfig(level=get_settings().log_level)
    yield


app = FastAPI(title="SWSA marketing agent", lifespan=lifespan)
log = logging.getLogger("agent")

# M1 only: in-memory dedupe. Replaced by the SQLite messages table in M2.
_seen: set[str] = set()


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


async def _echo(settings: Settings, sender: str, text: str) -> None:
    try:
        await whatsapp.send_text(settings, sender, f"Echo: {text}")
    except Exception:
        log.exception("echo reply failed")


@app.post("/webhook")
async def receive(
    request: Request,
    background: BackgroundTasks,
    settings: Settings = Depends(get_settings),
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
                msg_id, sender = msg.get("id"), msg.get("from", "")
                if not msg_id or msg_id in _seen:
                    continue
                _seen.add(msg_id)
                if sender not in settings.echo_allowed:
                    log.info("ignored message from non-allowlisted sender")
                    continue
                if msg.get("type") == "text":
                    background.add_task(_echo, settings, sender, msg["text"]["body"])
    return Response(status_code=200)
