import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, main
from app.config import Settings, get_settings
from app.users import User
from app.whatsapp import MediaTooLarge

SECRET = "s3cret"
ADMIN = User("15550001", "Sam", "admin")
EDITOR = User("15550002", "Alex", "editor")

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


class FakeWhatsApp:
    """Records outbound calls; serves canned media. Same interface as WhatsAppClient."""

    def __init__(self):
        self.sent: list[tuple] = []
        self.media: dict[str, tuple[dict, bytes]] = {}  # media_id -> (info, bytes)
        self.fail_sends = False

    async def send_text(self, to, text):
        if self.fail_sends:
            raise RuntimeError("boom")
        self.sent.append(("text", to, text))
        return ["wamid.out"]

    async def send_buttons(self, to, body, buttons):
        self.sent.append(("buttons", to, body, buttons))

    async def send_media(self, to, kind, link, caption=None):
        self.sent.append((kind, to, link, caption))

    async def get_media_info(self, media_id):
        return {**self.media[media_id][0], "url": f"https://lookaside.example/{media_id}"}

    async def download(self, url, dest: Path, max_bytes):
        data = self.media[url.rsplit("/", 1)[1]][1]
        if len(data) > max_bytes:
            raise MediaTooLarge("too big")
        dest.write_bytes(data)
        return len(data)

    def add_media(self, media_id, mime, data, **info):
        self.media[media_id] = ({"mime_type": mime, "file_size": len(data), **info}, data)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        whatsapp_phone_number_id="1",
        whatsapp_access_token="t",
        whatsapp_app_secret=SECRET,
        whatsapp_verify_token="vt",
        public_base_url="https://agent.test",
        media_dir=str(tmp_path / "media"),
        database_path=str(tmp_path / "agent.db"),
        _env_file=None,
    )


@pytest.fixture
def wa():
    return FakeWhatsApp()


@pytest.fixture
def conn(settings):
    db.init(settings.database_path)
    c = db.connect(settings.database_path)
    yield c
    c.close()


@pytest.fixture
def users():
    return {ADMIN.phone: ADMIN, EDITOR.phone: EDITOR}


@pytest.fixture
def client(settings, wa, users, conn):
    main.app.dependency_overrides[get_settings] = lambda: settings
    main.app.dependency_overrides[main.get_users] = lambda: users
    main.app.dependency_overrides[main.get_wa] = lambda: wa
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def text_msg(msg_id="wamid.1", sender=ADMIN.phone, body="hi"):
    return {"id": msg_id, "from": sender, "type": "text", "text": {"body": body}}


def media_msg(kind, media_id, msg_id="wamid.m1", sender=ADMIN.phone, caption=None):
    m = {"id": media_id}
    if caption:
        m["caption"] = caption
    return {"id": msg_id, "from": sender, "type": kind, kind: m}


def button_msg(button_id, msg_id="wamid.b1", sender=ADMIN.phone):
    return {
        "id": msg_id,
        "from": sender,
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": button_id, "title": "OK"}},
    }


def webhook_body(*messages, statuses=()):
    return json.dumps(
        {
            "entry": [
                {"changes": [{"value": {"messages": list(messages), "statuses": list(statuses)}}]}
            ]
        }
    ).encode()


def signed_post(client, body: bytes, sign=True):
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": sig if sign else "sha256=bad"}
    )
