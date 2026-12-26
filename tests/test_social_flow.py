"""M3: agent loop, approval state machine, executor and the must-pass safety tests (docs/12)."""

from pathlib import Path

from app import actions
from tests.conftest import (
    ADMIN,
    EDITOR,
    JPEG,
    MP4,
    button_msg,
    llm_response,
    media_msg,
    signed_post,
    text_block,
    text_msg,
    tool_use,
    webhook_body,
)


def rows(conn, sql, *args):
    return conn.execute(sql, args).fetchall()


def send(env, *messages):
    return signed_post(env.client, webhook_body(*messages))


def draft_and_ask(caption="Spring camp opens Monday! #SWSA", media_id=None, **extra):
    """Two scripted model turns: draft, then request approval for the action it created."""
    args = {"caption": caption, **({"media_id": media_id} if media_id else {}), **extra}
    return [
        llm_response(tool_use("draft_social_post", args, "t1")),
        llm_response(tool_use("request_approval", {"action_id": 1}, "t2")),
    ]


def send_media_ack(env, *messages):
    """A media message also goes to the model; script its reply so the run is not an error."""
    env.llm.responses = [llm_response(text_block("Got it. What should the post say?"))]
    return send(env, *messages)


def start_video_draft(env, wa, msg_prefix="a"):
    """User sends a video, then asks for a post. Returns after the preview is shown."""
    wa.add_media("v1", "video/mp4", MP4)
    send_media_ack(env, media_msg("video", "v1", msg_id=f"{msg_prefix}1"))
    env.llm.responses = [llm_response(text_block("What should the caption say?"))]
    send(env, text_msg(f"{msg_prefix}2", body="post it"))
    env.llm.responses = draft_and_ask(media_id=1)
    send(env, text_msg(f"{msg_prefix}3", body="Spring camp opens Monday"))


# ------------------------------------------------------------------ safety


def test_stranger_never_reaches_the_model(agent_env, wa, conn):
    agent_env.llm.responses = [llm_response(text_block("hi"))]
    send(agent_env, text_msg(sender="19990000"))
    assert agent_env.llm.calls == [] and wa.sent == []


def test_model_cannot_post_without_an_approved_action(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    assert buffer.uploads == [] and buffer.posts == []
    a = actions.get(conn, 1)
    assert a["status"] == "AWAITING_APPROVAL"


def test_model_tools_are_draft_only(agent_env, wa, conn):
    agent_env.llm.responses = [llm_response(text_block("hello"))]
    send(agent_env, text_msg())
    names = {t["name"] for t in agent_env.llm.calls[0]["tools"]}
    assert names == {"draft_social_post", "request_approval", "get_pending", "cancel_action"}


def test_agent_module_cannot_reach_buffer_or_executor():
    """Structural guarantee: app/agent.py imports neither the Buffer client nor the executor."""
    import ast

    imported = set()
    for node in ast.walk(ast.parse(Path("app/agent.py").read_text())):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported |= {f"{node.module}.{a.name}" for a in node.names}
    assert not {
        i for i in imported if any(w in i for w in ("buffer", "executor", "site_git", "github"))
    }
    # and it never names the only function that commits and pushes the website
    assert "apply_and_push" not in Path("app/agent.py").read_text()


def test_unknown_tool_is_an_error_not_an_action(agent_env, wa, conn, buffer):
    agent_env.llm.responses = [
        llm_response(tool_use("publish_social_post", {"x": 1})),
        llm_response(text_block("sorry")),
    ]
    send(agent_env, text_msg())
    assert buffer.posts == []
    result = agent_env.llm.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True


def test_editor_cannot_approve_someone_elses_draft(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    wa.sent.clear()
    send(agent_env, button_msg("approve:1", msg_id="bx", sender=EDITOR.phone))
    assert buffer.posts == [] and actions.get(conn, 1)["status"] == "AWAITING_APPROVAL"
    assert "no longer active" in wa.sent[-1][2]


def test_site_pr_needs_admin():
    assert actions.can_approve("admin", "site_pr")
    assert not actions.can_approve("editor", "site_pr")
    assert actions.can_approve("editor", "social_post")


# ------------------------------------------------------------------ happy paths


def test_video_flow_end_to_end_posts_to_three_channels(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    kinds = [m[0] for m in wa.sent]
    assert "video" in kinds and "buttons" in kinds
    buttons = next(m for m in wa.sent if m[0] == "buttons")
    assert [b[0] for b in buttons[3]] == ["approve:1", "edit:1", "cancel:1"]
    assert "Instagram (Reel), Facebook (Reel), TikTok" in buttons[2]

    wa.sent.clear()
    send(agent_env, button_msg("approve:1"))
    assert [p["channel"] for p in buffer.posts] == ["instagram", "facebook", "tiktok"]
    assert buffer.uploads and len(buffer.uploads) == 1  # uploaded once, reused
    assert all(p["kind"] == "video" and p["asset_id"] == "asset-1" for p in buffer.posts)
    assert actions.get(conn, 1)["status"] == "DONE"
    assert len(rows(conn, "SELECT * FROM social_posts WHERE status='created'")) == 3
    assert "drafts in Buffer" in wa.sent[-1][2]


def test_image_flow_goes_to_instagram_and_facebook_only(agent_env, wa, conn, buffer):
    wa.add_media("i1", "image/jpeg", JPEG)
    send_media_ack(agent_env, media_msg("image", "i1", msg_id="m1"))
    agent_env.llm.responses = draft_and_ask(media_id=1)
    send(agent_env, text_msg("m2", body="holiday hours post"))
    send(agent_env, button_msg("approve:1"))
    assert [p["channel"] for p in buffer.posts] == ["instagram", "facebook"]
    assert all(p["kind"] == "image" for p in buffer.posts)


def test_live_mode_is_not_draft(agent_env, wa, conn, buffer, settings):
    settings.buffer_save_to_draft = False
    start_video_draft(agent_env, wa)
    wa.sent.clear()
    send(agent_env, button_msg("approve:1"))
    assert all(p["draft"] is False for p in buffer.posts)
    assert "publish now" in wa.sent[-1][2]


def test_text_only_requires_explicit_ok(agent_env, wa, conn, buffer):
    agent_env.llm.responses = [
        llm_response(tool_use("draft_social_post", {"caption": "Holiday hours"}, "t1")),
        llm_response(text_block("Do you have an image or video?")),
    ]
    send(agent_env, text_msg(body="post our holiday hours"))
    assert rows(conn, "SELECT * FROM pending_actions") == []
    assert agent_env.llm.calls[1]["messages"][-1]["content"][0]["is_error"] is True

    agent_env.llm.responses = [
        llm_response(
            tool_use("draft_social_post", {"caption": "Holiday hours", "text_only_ok": True}, "t1")
        ),
        llm_response(tool_use("request_approval", {"action_id": 1}, "t2")),
    ]
    send(agent_env, text_msg("m2", body="no image, Facebook only"))
    send(agent_env, button_msg("approve:1"))
    assert [p["channel"] for p in buffer.posts] == ["facebook"]
    assert buffer.uploads == [] and buffer.posts[0]["asset_id"] is None


def test_caption_over_limit_is_rejected_by_code(agent_env, wa, conn):
    wa.add_media("v1", "video/mp4", MP4)
    send_media_ack(agent_env, media_msg("video", "v1", msg_id="m1"))
    agent_env.llm.responses = [
        llm_response(tool_use("draft_social_post", {"caption": "x" * 2300, "media_id": 1}, "t1")),
        llm_response(text_block("shortening")),
    ]
    send(agent_env, text_msg("m2", body="post"))
    err = agent_env.llm.calls[-1]["messages"][-1]["content"][0]
    assert err["is_error"] and "instagram allows 2200" in err["content"]
    assert rows(conn, "SELECT * FROM pending_actions") == []


def test_other_users_media_cannot_be_attached(agent_env, wa, conn):
    wa.add_media("v1", "video/mp4", MP4)
    send_media_ack(agent_env, media_msg("video", "v1", msg_id="m1", sender=EDITOR.phone))
    agent_env.llm.responses = [
        llm_response(tool_use("draft_social_post", {"caption": "hi", "media_id": 1}, "t1")),
        llm_response(text_block("ok")),
    ]
    send(agent_env, text_msg("m2", body="use that video"))  # sent by ADMIN
    assert agent_env.llm.calls[0]["messages"]  # model ran
    assert agent_env.llm.calls[-1]["messages"][-1]["content"][0]["is_error"]
    assert rows(conn, "SELECT * FROM pending_actions") == []


# ------------------------------------------------------------------ approval state machine


def test_double_tap_approve_posts_once(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    send(agent_env, button_msg("approve:1", msg_id="b1"))
    wa.sent.clear()
    send(agent_env, button_msg("approve:1", msg_id="b2"))
    assert len(buffer.posts) == 3 and len(buffer.uploads) == 1
    assert "no longer active" in wa.sent[-1][2]


def test_cancel_button_then_stale_approve(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    send(agent_env, button_msg("cancel:1", msg_id="b1"))
    assert actions.get(conn, 1)["status"] == "CANCELLED"
    wa.sent.clear()
    send(agent_env, button_msg("approve:1", msg_id="b2"))
    assert buffer.posts == [] and "no longer active" in wa.sent[-1][2]


def test_edit_button_reopens_draft_and_revision_reuses_it(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    wa.sent.clear()
    send(agent_env, button_msg("edit:1", msg_id="b1"))
    assert actions.get(conn, 1)["status"] == "DRAFTING" and "what would you like" in wa.sent[-1][2]
    send(agent_env, button_msg("approve:1", msg_id="b2"))  # approve while editing: stale
    assert buffer.posts == []

    agent_env.llm.responses = [
        llm_response(
            tool_use("draft_social_post", {"caption": "Short! #SWSA", "media_id": 1}, "t1")
        ),
        llm_response(tool_use("request_approval", {"action_id": 1}, "t2")),
    ]
    send(agent_env, text_msg("m9", body="make it shorter"))
    a = actions.get(conn, 1)
    assert a["status"] == "AWAITING_APPROVAL" and a["payload"]["caption"] == "Short! #SWSA"
    assert len(rows(conn, "SELECT * FROM pending_actions")) == 1  # revised in place


def test_start_new_cancels_the_open_draft(agent_env, wa, conn):
    start_video_draft(agent_env, wa)
    agent_env.llm.responses = [
        llm_response(
            tool_use(
                "draft_social_post",
                {"caption": "Other", "text_only_ok": True, "start_new": True},
                "t1",
            )
        ),
        llm_response(text_block("drafted")),
    ]
    send(agent_env, text_msg("m9", body="actually a different post"))
    st = {r["id"]: r["status"] for r in rows(conn, "SELECT id, status FROM pending_actions")}
    assert st == {1: "CANCELLED", 2: "DRAFTING"}


def test_yes_approves_only_when_exactly_one_awaiting(agent_env, wa, conn, buffer):
    # nothing awaiting: "yes" goes to the model, not the executor
    agent_env.llm.responses = [llm_response(text_block("Yes to what?"))]
    send(agent_env, text_msg("m1", body="yes"))
    assert len(agent_env.llm.calls) == 1 and buffer.posts == []
    start_video_draft(agent_env, wa, "b")
    calls_before = len(agent_env.llm.calls)
    send(agent_env, text_msg("m9", body="Yes!"))
    assert len(buffer.posts) == 3 and len(agent_env.llm.calls) == calls_before


def test_cancel_all_and_status_skip_the_model(agent_env, wa, conn):
    start_video_draft(agent_env, wa)
    calls = len(agent_env.llm.calls)
    wa.sent.clear()
    send(agent_env, text_msg("s1", body="status"))
    assert "awaiting approval" in wa.sent[-1][2]
    send(agent_env, text_msg("s2", body="cancel all"))
    assert "Cancelled 1" in wa.sent[-1][2] and actions.get(conn, 1)["status"] == "CANCELLED"
    assert len(agent_env.llm.calls) == calls


def test_expired_draft_is_cancelled(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    conn.execute("UPDATE pending_actions SET expires_at='2000-01-01T00:00:00+00:00'")
    conn.commit()
    wa.sent.clear()
    send(agent_env, button_msg("approve:1"))
    assert buffer.posts == [] and "no longer active" in wa.sent[-1][2]
    assert actions.get(conn, 1)["status"] == "CANCELLED"


# ------------------------------------------------------------------ executor failures


def test_partial_failure_is_reported_per_channel(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    buffer.fail_channels = {"tiktok"}
    wa.sent.clear()
    send(agent_env, button_msg("approve:1"))
    msg = wa.sent[-1][2]
    assert "Instagram (Reel), Facebook (Reel)" in msg and "Could not post to TikTok" in msg
    assert actions.get(conn, 1)["status"] == "DONE"
    st = {r["channel"]: r["status"] for r in rows(conn, "SELECT channel, status FROM social_posts")}
    assert st == {"instagram": "created", "facebook": "created", "tiktok": "error"}


def test_total_failure_marks_failed(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    buffer.fail_channels = {"instagram", "facebook", "tiktok"}
    send(agent_env, button_msg("approve:1"))
    assert actions.get(conn, 1)["status"] == "FAILED"


def test_upload_failure_posts_nothing(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    buffer.fail_upload = True
    wa.sent.clear()
    send(agent_env, button_msg("approve:1"))
    assert buffer.posts == [] and actions.get(conn, 1)["status"] == "FAILED"
    assert "upload to Buffer failed" in wa.sent[-1][2]


def test_missing_media_file_fails_cleanly(agent_env, wa, conn, buffer):
    start_video_draft(agent_env, wa)
    Path(rows(conn, "SELECT path FROM media")[0]["path"]).unlink()
    wa.sent.clear()
    send(agent_env, button_msg("approve:1"))
    assert buffer.posts == [] and "send it again" in wa.sent[-1][2]


# ------------------------------------------------------------------ agent plumbing


def test_system_prompt_has_brand_voice_cached_and_user(agent_env, wa, conn):
    agent_env.llm.responses = [llm_response(text_block("hello"))]
    send(agent_env, text_msg())
    system = agent_env.llm.calls[0]["system"]
    assert "Always use #SWSA" in system[0]["text"] and system[0]["cache_control"] == {
        "type": "ephemeral"
    }
    assert "Reggie" not in str(system) and "Sam (role: admin)" in system[1]["text"]
    assert "cache_control" not in system[1]


def test_history_context_and_media_ids_reach_the_model(agent_env, wa, conn):
    wa.add_media("v1", "video/mp4", MP4)
    send_media_ack(agent_env, media_msg("video", "v1", msg_id="m1", caption="camp day"))
    agent_env.llm.responses = [llm_response(text_block("Got it, what caption?"))]
    send(agent_env, text_msg("m2", body="post this"))
    msgs = agent_env.llm.calls[0]["messages"]
    assert msgs[0]["role"] == "user"
    blocks = msgs[-1]["content"]
    assert "[Sent a video, media_id=1] camp day" in blocks[0]["text"] or "media_id=1" in str(msgs)
    assert "no open drafts" in blocks[-1]["text"]
    # the model's reply was sent to the user
    assert wa.sent[-1][2].startswith("Got it")


def test_refusal_gets_a_polite_reply(agent_env, wa, conn):
    agent_env.llm.responses = [llm_response(stop_reason="refusal")]
    send(agent_env, text_msg())
    assert "can't help with that" in wa.sent[-1][2]
    assert rows(conn, "SELECT * FROM audit_log WHERE event='model_refusal'")


def test_iteration_cap(agent_env, wa, conn, settings):
    settings.claude_max_iterations = 3
    agent_env.llm.responses = [llm_response(tool_use("get_pending", {}, f"t{i}")) for i in range(5)]
    send(agent_env, text_msg())
    assert len(agent_env.llm.calls) == 3 and "too many steps" in wa.sent[-1][2]


def test_llm_exception_gets_apology_not_silence(agent_env, wa, conn):
    class Boom(Exception):
        pass

    async def explode(**kw):
        raise Boom()

    agent_env.llm.create = explode
    assert send(agent_env, text_msg()).status_code == 200
    assert "problem on my end" in wa.sent[-1][2]


def test_get_pending_and_cancel_action_tools(agent_env, wa, conn):
    start_video_draft(agent_env, wa)
    agent_env.llm.responses = [
        llm_response(tool_use("get_pending", {}, "t1")),
        llm_response(tool_use("cancel_action", {"action_id": 1}, "t2")),
        llm_response(text_block("Dropped it.")),
    ]
    send(agent_env, text_msg("m9", body="drop the draft"))
    first = agent_env.llm.calls[-2]["messages"][-1]["content"][0]["content"]
    assert '"action_id": 1' in first
    assert actions.get(conn, 1)["status"] == "CANCELLED"


def test_tool_results_are_batched_in_one_user_message(agent_env, wa, conn):
    agent_env.llm.responses = [
        llm_response(tool_use("get_pending", {}, "a"), tool_use("get_pending", {}, "b")),
        llm_response(text_block("done")),
    ]
    send(agent_env, text_msg())
    last = agent_env.llm.calls[1]["messages"][-1]
    assert last["role"] == "user" and [r["tool_use_id"] for r in last["content"]] == ["a", "b"]


# ------------------------------------------------------------------ role and multi-action edges


def _insert_action(conn, phone, kind, status="AWAITING_APPROVAL"):
    from app import db

    db.ensure_user(conn, EDITOR if phone == EDITOR.phone else ADMIN)
    aid = actions.create(conn, phone, kind, {"caption": "x", "channels": []})
    actions.transition(conn, aid, "DRAFTING", status)
    return aid


def test_editor_cannot_approve_site_pr(agent_env, wa, conn, buffer):
    aid = _insert_action(conn, EDITOR.phone, "site_pr")
    send(agent_env, button_msg(f"approve:{aid}", sender=EDITOR.phone))
    assert "Only an admin" in wa.sent[-1][2]
    assert actions.get(conn, aid)["status"] == "AWAITING_APPROVAL"
    assert rows(conn, "SELECT * FROM audit_log WHERE event='approval_denied'")


def test_admin_can_approve_other_users_draft_but_non_social_kinds_are_not_run_yet(
    agent_env, wa, conn, buffer
):
    aid = _insert_action(conn, EDITOR.phone, "site_pr")
    send(agent_env, button_msg(f"approve:{aid}"))  # ADMIN taps
    assert "can't run that kind" in wa.sent[-1][2] and buffer.posts == []
    assert actions.get(conn, aid)["status"] == "AWAITING_APPROVAL"


def test_yes_with_two_drafts_waiting_asks_which(agent_env, wa, conn, buffer):
    _insert_action(conn, ADMIN.phone, "social_post")
    _insert_action(conn, ADMIN.phone, "site_commit")
    send(agent_env, text_msg("y1", body="yes"))
    assert "more than one draft" in wa.sent[-1][2]
    assert buffer.posts == [] and agent_env.llm.calls == []


def test_messages_from_one_user_are_handled_one_at_a_time(agent_env, wa, conn, settings):
    """Two quick messages from the same user must not interleave (double tap, fast follow-up)."""
    import asyncio

    from app.gateway import InboundEvent

    order = []

    async def slow_create(*, system, tools, messages):
        order.append("start")
        await asyncio.sleep(0.02)
        order.append("end")
        return llm_response(text_block("ok"))

    agent_env.llm.create = slow_create

    async def go():
        ev = InboundEvent(user=ADMIN, kind="text", text="hello")
        await asyncio.gather(
            agent_env.handler(settings, conn, wa, ev), agent_env.handler(settings, conn, wa, ev)
        )

    # history needs at least one stored message for the agent to run
    from app import db

    db.ensure_user(conn, ADMIN)
    db.record_inbound(conn, "w-lock", ADMIN.phone, "text", "hello")
    asyncio.run(go())
    assert order == ["start", "end", "start", "end"]
