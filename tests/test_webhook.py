"""Webhook-level behavior, including the must-pass safety tests from docs/12."""

from pathlib import Path

from app import db
from tests.conftest import (
    ADMIN,
    EDITOR,
    JPEG,
    MP4,
    button_msg,
    media_msg,
    signed_post,
    text_msg,
    webhook_body,
)


def rows(conn, sql, *args):
    return conn.execute(sql, args).fetchall()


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


def test_bad_signature_rejected(client, wa, conn):
    assert signed_post(client, webhook_body(text_msg()), sign=False).status_code == 403
    assert wa.sent == []
    assert rows(conn, "SELECT * FROM messages") == []


def test_stranger_gets_no_reply_and_is_audited(client, wa, conn):
    assert signed_post(client, webhook_body(text_msg(sender="19990000"))).status_code == 200
    assert wa.sent == []
    assert rows(conn, "SELECT * FROM messages") == []
    ev = rows(conn, "SELECT actor, event FROM audit_log")
    assert [(e["actor"], e["event"]) for e in ev] == [("19990000", "rejected_sender")]


def test_stranger_media_is_not_downloaded(client, wa, conn):
    wa.add_media("m1", "video/mp4", MP4)
    body = webhook_body(media_msg("video", "m1", sender="19990000"))
    assert signed_post(client, body).status_code == 200
    assert rows(conn, "SELECT * FROM media") == []
    assert wa.sent == []


def test_text_stored_and_acknowledged(client, wa, conn):
    assert signed_post(client, webhook_body(text_msg(body="hello"))).status_code == 200
    assert wa.sent == [("text", ADMIN.phone, "Echo: hello")]
    msgs = rows(conn, "SELECT direction, type, body FROM messages ORDER BY id")
    assert [(m["direction"], m["type"], m["body"]) for m in msgs] == [
        ("in", "text", "hello"),
        ("out", "text", "Echo: hello"),
    ]
    assert rows(conn, "SELECT name, role FROM users")[0]["role"] == "admin"


def test_same_message_twice_processes_once(client, wa, conn):
    body = webhook_body(text_msg())
    assert signed_post(client, body).status_code == 200
    assert signed_post(client, body).status_code == 200
    assert len(wa.sent) == 1
    assert len(rows(conn, "SELECT * FROM messages WHERE direction='in'")) == 1


def test_video_stored_and_linked(client, wa, conn, settings):
    wa.add_media("m1", "video/mp4", MP4)
    assert (
        signed_post(client, webhook_body(media_msg("video", "m1", caption="camp"))).status_code
        == 200
    )
    media = rows(conn, "SELECT * FROM media")
    assert (
        len(media) == 1 and media[0]["kind"] == "video" and media[0]["uploaded_by"] == ADMIN.phone
    )
    assert len(media[0]["public_id"]) == 32
    assert Path(media[0]["path"]).read_bytes() == MP4
    msg = rows(conn, "SELECT * FROM messages WHERE direction='in'")[0]
    assert msg["media_id"] == media[0]["id"] and msg["body"] == "camp"
    url = f"https://agent.test/media/{media[0]['public_id']}.mp4"
    assert wa.sent[0][2].endswith(url)


def test_image_stored(client, wa, conn):
    wa.add_media("i1", "image/jpeg", JPEG)
    assert signed_post(client, webhook_body(media_msg("image", "i1"))).status_code == 200
    assert rows(conn, "SELECT kind, mime_type FROM media")[0]["mime_type"] == "image/jpeg"


def test_disallowed_mime_rejected(client, wa, conn):
    wa.add_media("v1", "video/quicktime", MP4)
    signed_post(client, webhook_body(media_msg("video", "v1")))
    assert rows(conn, "SELECT * FROM media") == []
    assert "MP4" in wa.sent[0][2]


def test_mislabeled_file_rejected_and_not_kept(client, wa, conn, settings):
    wa.add_media("i1", "image/png", b"<html>not a png</html>")
    signed_post(client, webhook_body(media_msg("image", "i1")))
    assert rows(conn, "SELECT * FROM media") == []
    import os

    assert os.listdir(settings.media_dir) == []
    assert "valid" in wa.sent[0][2]


def test_oversized_file_rejected(client, wa, conn, settings):
    settings.media_max_bytes = 10
    wa.add_media("v1", "video/mp4", MP4)
    signed_post(client, webhook_body(media_msg("video", "v1")))
    assert rows(conn, "SELECT * FROM media") == []
    assert "too large" in wa.sent[0][2]


def test_button_reply_recorded(client, wa, conn):
    signed_post(client, webhook_body(button_msg("approve:7")))
    assert (
        rows(conn, "SELECT type, body FROM messages WHERE direction='in'")[0]["body"] == "approve:7"
    )
    assert wa.sent == [("text", ADMIN.phone, "Button: approve:7")]


def test_unsupported_type_gets_polite_reply(client, wa, conn):
    msg = {"id": "wamid.s", "from": EDITOR.phone, "type": "sticker", "sticker": {}}
    signed_post(client, webhook_body(msg))
    assert "only read text" in wa.sent[0][2]


def test_failed_reply_does_not_break_processing(client, wa, conn):
    wa.fail_sends = True
    assert signed_post(client, webhook_body(text_msg())).status_code == 200
    assert rows(conn, "SELECT * FROM messages WHERE direction='out'") == []


def test_status_events_are_ignored(client, wa, conn):
    body = webhook_body(statuses=[{"id": "x", "status": "failed"}])
    assert signed_post(client, body).status_code == 200
    assert wa.sent == []


def test_audit_has_no_message_bodies(client, conn):
    signed_post(client, webhook_body(text_msg(body="super private words")))
    dump = " ".join(str(dict(r)) for r in rows(conn, "SELECT * FROM audit_log"))
    assert "super private" not in dump and "message_in" in dump


def test_cleanup_via_db(conn):
    assert db.cleanup(conn, 90) == {"media_deleted": 0, "bodies_purged": 0}
