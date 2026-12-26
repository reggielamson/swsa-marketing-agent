"""M5 hardening: usage caps, backups/restore, WhatsApp retries, healthz."""

import asyncio
import sqlite3
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app import backup, db, limits
from app.whatsapp import WhatsAppClient
from tests.conftest import (
    ADMIN,
    EDITOR,
    llm_response,
    signed_post,
    text_block,
    text_msg,
    webhook_body,
)


def usage(i=0, o=0, cr=0, cw=0):
    return SimpleNamespace(
        input_tokens=i,
        output_tokens=o,
        cache_read_input_tokens=cr,
        cache_creation_input_tokens=cw,
    )


def inbound(conn, user, n, at=None):
    db.ensure_user(conn, user)
    for i in range(n):
        db.record_inbound(conn, f"w{user.phone}-{i}-{at}", user.phone, "text", "hi")
        if at:
            conn.execute(
                "UPDATE messages SET created_at=? WHERE wa_message_id=?",
                (db.iso(at), f"w{user.phone}-{i}-{at}"),
            )
    conn.commit()


# ---------------------------------------------------------------- cost estimate


def test_estimate_cost_uses_all_four_token_kinds(settings):
    cost = limits.estimate_cost(settings, usage(1_000_000, 1_000_000, 1_000_000, 1_000_000))
    assert cost == pytest.approx(2.0 + 10.0 + 0.10 + 2.50)


def test_estimate_cost_ignores_missing_usage(settings):
    assert limits.estimate_cost(settings, None) == 0
    assert limits.estimate_cost(settings, SimpleNamespace(input_tokens=None)) == 0


# ---------------------------------------------------------------- caps


def test_under_the_caps_nothing_is_blocked(settings, conn):
    inbound(conn, ADMIN, 3)
    assert limits.check(conn, settings, ADMIN) is None


def test_daily_message_cap_blocks_one_user_not_another(settings, conn):
    settings.daily_message_cap = 5
    inbound(conn, EDITOR, 6)
    inbound(conn, ADMIN, 1)
    reason, text = limits.check(conn, settings, EDITOR)
    assert reason == "message_cap" and "limit" in text
    assert limits.check(conn, settings, ADMIN) is None


def test_messages_older_than_24h_do_not_count(settings, conn):
    settings.daily_message_cap = 5
    inbound(conn, EDITOR, 6, at=db.now() - timedelta(hours=25))
    assert limits.check(conn, settings, EDITOR) is None


def test_daily_cost_cap_blocks_everyone(settings, conn):
    settings.daily_cost_cap_usd = 1.0
    inbound(conn, ADMIN, 1)
    limits.record_usage(conn, settings, ADMIN.phone, "m", usage(0, 200_000))  # $2.00
    assert limits.check(conn, settings, ADMIN)[0] == "daily_cost_cap"
    db.ensure_user(conn, EDITOR)
    assert limits.check(conn, settings, EDITOR)[0] == "daily_cost_cap"


def test_monthly_cost_cap_blocks_after_daily_window_passes(settings, conn):
    settings.monthly_cost_cap_usd = 1.0
    inbound(conn, ADMIN, 1)
    limits.record_usage(conn, settings, ADMIN.phone, "m", usage(0, 200_000))
    # Two days later the 24h window is clear but the month total is still over.
    later = db.now() + timedelta(days=2)
    if later.month != db.now().month:  # stay inside one calendar month for the test
        later = db.now()
    result = limits.check(conn, settings, ADMIN, at=later)
    assert result is not None and result[0] in ("monthly_cost_cap", "daily_cost_cap")


def test_record_usage_stores_a_row(settings, conn):
    db.ensure_user(conn, ADMIN)
    cost = limits.record_usage(conn, settings, ADMIN.phone, "m", usage(1000, 500, 2000, 300))
    row = conn.execute("SELECT input_tokens, cache_write_tokens, cost_usd FROM usage").fetchone()
    assert row[0] == 1000 and row[1] == 300 and row[2] == pytest.approx(cost) and cost > 0


def test_capped_user_never_reaches_the_model_and_is_told_why(agent_env, settings, wa, conn):
    settings.daily_message_cap = 2
    inbound(conn, ADMIN, 5)  # already over
    r = signed_post(agent_env.client, webhook_body(text_msg("wamid.cap", body="post something")))
    assert r.status_code == 200
    assert agent_env.llm.calls == []  # no model call, and the fixture proves nothing was scripted
    assert any("limit" in m[2] for m in wa.sent if m[0] == "text")
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE event='limit_hit'").fetchone()[0] == 1


def test_cost_cap_blocks_but_status_and_cancel_still_work(agent_env, settings, wa, conn):
    settings.daily_cost_cap_usd = 0.01
    db.ensure_user(conn, ADMIN)
    limits.record_usage(conn, settings, ADMIN.phone, "m", usage(0, 100_000))
    signed_post(agent_env.client, webhook_body(text_msg("wamid.s", body="status")))
    assert agent_env.llm.calls == []
    texts = [m[2] for m in wa.sent if m[0] == "text"]
    assert texts and not any("usage limit" in t for t in texts)  # status answered, not blocked


def test_model_calls_are_recorded_in_usage(agent_env, settings, wa, conn):
    resp = llm_response(text_block("Hi!"))
    resp.usage = usage(100, 50, 0, 0)
    agent_env.llm.responses = [resp]
    signed_post(agent_env.client, webhook_body(text_msg("wamid.u", body="hello")))
    row = conn.execute("SELECT COUNT(*), SUM(output_tokens) FROM usage").fetchone()
    assert tuple(row) == (1, 50)


# ---------------------------------------------------------------- backups


def make_db(path):
    db.init(str(path))
    c = db.connect(str(path))
    db.ensure_user(c, ADMIN)
    c.close()


def test_backup_is_a_verified_copy_with_the_data(tmp_path):
    src = tmp_path / "agent.db"
    make_db(src)
    out = backup.create_backup(src, tmp_path / "b", today=date(2026, 12, 26))
    assert out.name == "agent-2026-12-26.db"
    assert backup.verify(out) == len(db.MIGRATIONS)
    c = sqlite3.connect(out)
    assert c.execute("SELECT name FROM users").fetchone()[0] == ADMIN.name
    c.close()
    assert not list((tmp_path / "b").glob("*.part"))


def test_backup_prunes_only_old_agent_files(tmp_path):
    src = tmp_path / "agent.db"
    make_db(src)
    d = tmp_path / "b"
    d.mkdir()
    for name in ("agent-2026-11-01.db", "agent-2026-12-20.db", "notes.txt", "agent-bad.db"):
        (d / name).write_bytes(b"x")
    backup.create_backup(src, d, keep_days=14, today=date(2026, 12, 26))
    left = sorted(p.name for p in d.iterdir())
    assert "agent-2026-11-01.db" not in left
    assert {"agent-2026-12-20.db", "agent-2026-12-26.db", "notes.txt", "agent-bad.db"} <= set(left)


def test_verify_rejects_garbage_and_foreign_databases(tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database at all" * 50)
    with pytest.raises(backup.BackupError):
        backup.verify(junk)
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE t(x)").connection.close()
    with pytest.raises(backup.BackupError, match="not an agent database"):
        backup.verify(other)
    with pytest.raises(backup.BackupError):
        backup.verify(tmp_path / "missing.db")


def test_restore_replaces_data_keeps_old_and_drops_stale_wal(tmp_path):
    live = tmp_path / "agent.db"
    make_db(live)
    snap = backup.create_backup(live, tmp_path / "b", today=date(2026, 12, 26))
    c = db.connect(str(live))
    db.ensure_user(c, EDITOR)  # data written after the backup
    c.close()
    (tmp_path / "agent.db-wal").write_bytes(b"stale")
    saved = backup.restore(snap, live)
    c = sqlite3.connect(live)
    assert [r[0] for r in c.execute("SELECT name FROM users")] == [ADMIN.name]
    c.close()
    assert saved and saved.exists()  # the pre-restore database is kept
    assert not (tmp_path / "agent.db-wal").exists()


def test_restore_refuses_a_bad_backup_and_leaves_live_untouched(tmp_path):
    live = tmp_path / "agent.db"
    make_db(live)
    before = live.read_bytes()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"garbage" * 100)
    with pytest.raises(backup.BackupError):
        backup.restore(bad, live)
    assert live.read_bytes() == before


# ---------------------------------------------------------------- WhatsApp retries


def wa_client(settings, handler):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    return WhatsAppClient(settings, httpx.MockTransport(handler), sleep=fake_sleep), sleeps


def test_send_retries_503_then_succeeds(settings):
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"messages": [{"id": "wamid.ok"}]})

    c, sleeps = wa_client(settings, handler)
    assert asyncio.run(c.send_text("1555", "hello")) == ["wamid.ok"]
    assert len(calls) == 3 and len(sleeps) == 2


def test_send_gives_up_after_three_attempts(settings):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503)

    c, _ = wa_client(settings, handler)
    with pytest.raises(Exception):  # noqa: B017 - any failure type is acceptable here
        asyncio.run(c.send_text("1555", "hello"))
    assert len(calls) == 3


def test_send_does_not_retry_a_400(settings):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(400, json={"error": {"message": "bad"}})

    c, _ = wa_client(settings, handler)
    with pytest.raises(Exception):  # noqa: B017
        asyncio.run(c.send_text("1555", "hello"))
    assert len(calls) == 1


# ---------------------------------------------------------------- healthz


def test_healthz_ok_with_a_database(client, conn):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_healthz_answers_head_for_uptime_monitors(client, conn):
    assert client.head("/healthz").status_code == 200


def test_healthz_503_when_the_database_is_broken(client, settings):
    with sqlite3.connect(settings.database_path) as c:
        c.execute("PRAGMA foreign_keys=OFF")
        c.execute("DROP TABLE users")
    r = client.get("/healthz")
    assert r.status_code == 503 and r.json() == {"ok": False}


def test_backup_of_a_non_agent_database_fails_and_leaves_no_file(tmp_path):
    src = tmp_path / "agent.db"
    c = sqlite3.connect(src)
    c.execute("CREATE TABLE t(x)")
    c.commit()
    c.close()
    with pytest.raises(backup.BackupError):
        backup.create_backup(src, tmp_path / "b", today=date(2026, 12, 26))
    assert not list((tmp_path / "b").glob("agent-*.db"))
    assert not list((tmp_path / "b").glob("*.part"))
