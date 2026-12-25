import asyncio
import json
import sqlite3
from datetime import timedelta

import httpx
import pytest

from app import db
from app.config import Settings
from app.users import User, UsersFileError, load_users
from app.whatsapp import MediaTooLarge, WhatsAppClient, WhatsAppError, split_text, verify_signature

# ---- users.yaml


def write(tmp_path, text):
    p = tmp_path / "users.yaml"
    p.write_text(text)
    return p


def test_load_users_ok_and_int_phone(tmp_path):
    p = write(
        tmp_path,
        "users:\n  - {phone: 15550001, name: Sam, role: admin}\n"
        "  - {phone: '15550002', name: Alex, role: editor}\n",
    )
    u = load_users(p)
    assert u["15550001"] == User("15550001", "Sam", "admin") and set(u) == {"15550001", "15550002"}


@pytest.mark.parametrize(
    "text",
    [
        "users: []",
        "users:\n  - {phone: '+15550001', name: Sam, role: admin}",
        "users:\n  - {phone: '15550001', name: Sam, role: owner}",
        "users:\n  - {phone: '15550001', name: '', role: admin}",
        "users:\n  - {phone: '15550001', name: A, role: admin}\n  - {phone: '15550001', name: B, role: admin}",
        "nonsense",
    ],
)
def test_load_users_rejects_bad_files(tmp_path, text):
    with pytest.raises(UsersFileError):
        load_users(write(tmp_path, text))


def test_load_users_missing_file(tmp_path):
    with pytest.raises(UsersFileError):
        load_users(tmp_path / "nope.yaml")


def test_example_users_file_is_valid():
    assert load_users("config/users.example.yaml")


# ---- database


def test_init_is_idempotent_and_sets_version(settings):
    db.init(settings.database_path)
    db.init(settings.database_path)
    c = db.connect(settings.database_path)
    assert c.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_audit_log_is_append_only(conn):
    db.audit(conn, "system", "x")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE audit_log SET event='y'")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM audit_log")


def test_status_enum_enforced(conn):
    db.ensure_user(conn, User("15550001", "Sam", "admin"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO pending_actions (user_phone, kind, status, payload, created_at, updated_at)"
            " VALUES ('15550001','social_post','BOGUS','{}','t','t')"
        )


def test_cleanup_removes_expired_media_and_blanks_old_bodies(conn, tmp_path):
    u = User("15550001", "Sam", "admin")
    db.ensure_user(conn, u)
    f = tmp_path / "old.mp4"
    f.write_bytes(b"x")
    mid = db.add_media(
        conn,
        public_id="a" * 32,
        kind="video",
        mime_type="video/mp4",
        path=str(f),
        uploaded_by=u.phone,
        retention_days=30,
    )
    row = db.record_inbound(conn, "w1", u.phone, "video", "caption")
    db.attach_media(conn, row, mid)
    later = db.now() + timedelta(days=91)
    assert db.cleanup(conn, 90, at=later) == {"media_deleted": 1, "bodies_purged": 1}
    assert not f.exists()
    m = conn.execute("SELECT media_id, body FROM messages").fetchone()
    assert m["media_id"] is None and m["body"] is None
    assert db.record_inbound(conn, "w1", u.phone, "video", "again") is None  # dedupe survives


def test_unexpired_media_kept(conn, tmp_path):
    u = User("15550001", "Sam", "admin")
    db.ensure_user(conn, u)
    f = tmp_path / "new.jpg"
    f.write_bytes(b"x")
    db.add_media(
        conn,
        public_id="b" * 32,
        kind="image",
        mime_type="image/jpeg",
        path=str(f),
        uploaded_by=u.phone,
        retention_days=30,
    )
    assert db.cleanup(conn, 90)["media_deleted"] == 0 and f.exists()


# ---- whatsapp


def test_signature():
    import hashlib
    import hmac

    body = b'{"a":1}'
    good = "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest()
    assert verify_signature("k", body, good)
    assert not verify_signature("k", body, good.replace("sha256=", ""))
    assert not verify_signature("k", body + b" ", good)
    assert not verify_signature("k", body, None)
    assert not verify_signature("other", body, good)


def test_split_text():
    assert split_text("short") == ["short"]
    assert split_text("  ") == []
    long = ("word " * 2000).strip()
    chunks = split_text(long, 100)
    assert all(len(c) <= 100 for c in chunks) and " ".join(chunks) == long
    assert [len(c) for c in split_text("x" * 250, 100)] == [100, 100, 50]
    para = split_text("a" * 60 + "\n\n" + "b" * 60, 100)
    assert para == ["a" * 60, "b" * 60]


def make_client(handler, settings=None):
    s = settings or Settings(
        whatsapp_phone_number_id="123",
        whatsapp_access_token="tok",
        whatsapp_app_secret="s",
        whatsapp_verify_token="v",
        _env_file=None,
    )
    return WhatsAppClient(s, transport=httpx.MockTransport(handler))


def test_send_text_payload_and_auth():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})

    ids = asyncio.run(make_client(handler).send_text("1555", "hi"))
    req = seen[0]
    assert ids == ["wamid.X"] and req.headers["authorization"] == "Bearer tok"
    assert req.url.path == "/v21.0/123/messages"
    assert json.loads(req.content) == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "1555",
        "type": "text",
        "text": {"body": "hi"},
    }


def test_send_text_splits_long_messages():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        return httpx.Response(200, json={"messages": [{"id": "w"}]})

    asyncio.run(make_client(handler).send_text("1", "word " * 2000))
    assert len(calls) > 1 and all(len(c["text"]["body"]) <= 4096 for c in calls)


def test_send_buttons_payload_and_limits():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        return httpx.Response(200, json={"messages": [{"id": "w"}]})

    c = make_client(handler)
    asyncio.run(c.send_buttons("1", "Post it?", [("approve:1", "Approve"), ("cancel:1", "Cancel")]))
    inter = calls[0]["interactive"]
    assert calls[0]["type"] == "interactive" and inter["type"] == "button"
    assert inter["action"]["buttons"][0] == {
        "type": "reply",
        "reply": {"id": "approve:1", "title": "Approve"},
    }
    with pytest.raises(ValueError):
        asyncio.run(c.send_buttons("1", "x", [(f"b{i}", "t") for i in range(4)]))
    with pytest.raises(ValueError):
        asyncio.run(c.send_buttons("1", "x", [("b", "t" * 21)]))


def test_send_media_payload():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        return httpx.Response(200, json={"messages": [{"id": "w"}]})

    c = make_client(handler)
    asyncio.run(c.send_media("1", "video", "https://x/v.mp4", "cap"))
    assert calls[0]["type"] == "video" and calls[0]["video"] == {
        "link": "https://x/v.mp4",
        "caption": "cap",
    }
    with pytest.raises(ValueError):
        asyncio.run(c.send_media("1", "document", "https://x"))


def test_send_error_hides_secrets():
    c = make_client(lambda req: httpx.Response(401, text="bad token"))
    with pytest.raises(WhatsAppError) as e:
        asyncio.run(c.send_text("1", "hi"))
    assert "Bearer" not in str(e.value) and "401" in str(e.value)


def test_media_info_rejects_bad_id():
    c = make_client(lambda req: httpx.Response(200, json={}))
    with pytest.raises(WhatsAppError):
        asyncio.run(c.get_media_info("../../etc/passwd"))


def test_download_streams_with_auth_and_cap(tmp_path):
    seen = []

    def handler(req):
        seen.append(req.headers.get("authorization"))
        return httpx.Response(200, content=b"x" * 100)

    c = make_client(handler)
    assert asyncio.run(c.download("https://cdn.test/f", tmp_path / "a", 1000)) == 100
    assert seen == ["Bearer tok"]
    with pytest.raises(MediaTooLarge):
        asyncio.run(c.download("https://cdn.test/f", tmp_path / "b", 50))
    assert not (tmp_path / "b").exists()
    with pytest.raises(WhatsAppError):
        asyncio.run(c.download("http://insecure/f", tmp_path / "c", 1000))
