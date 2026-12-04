import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app import main, whatsapp
from app.config import Settings, get_settings

SECRET = "s3cret"


@pytest.fixture
def client(monkeypatch):
    settings = Settings(
        whatsapp_phone_number_id="1",
        whatsapp_access_token="t",
        whatsapp_app_secret=SECRET,
        whatsapp_verify_token="vt",
        echo_allowed_phones="15550001",
        _env_file=None,
    )
    main.app.dependency_overrides[get_settings] = lambda: settings
    main._seen.clear()
    sent = []

    async def fake_send(_s, to, text):
        sent.append((to, text))

    monkeypatch.setattr(whatsapp, "send_text", fake_send)
    c = TestClient(main.app)
    c.sent = sent
    yield c
    main.app.dependency_overrides.clear()


def _post(client, sender="15550001", msg_id="wamid.1", sign=True):
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": msg_id,
                                    "from": sender,
                                    "type": "text",
                                    "text": {"body": "hi"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-Hub-Signature-256": sig if sign else "sha256=bad"}
    return client.post("/webhook", content=body, headers=headers)


def test_verify_ok(client):
    r = client.get(
        "/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "42"},
    )
    assert r.status_code == 200 and r.text == "42"


def test_verify_bad_token(client):
    r = client.get(
        "/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "42"}
    )
    assert r.status_code == 403


def test_bad_signature_rejected(client):
    assert _post(client, sign=False).status_code == 403
    assert client.sent == []


def test_echo_and_dedupe(client):
    assert _post(client).status_code == 200
    assert _post(client).status_code == 200
    assert client.sent == [("15550001", "Echo: hi")]


def test_stranger_ignored(client):
    assert _post(client, sender="19990000").status_code == 200
    assert client.sent == []
