"""M4 Task 8: the whole website flow through the webhook, handler, agent and executor."""

import asyncio
import io

from PIL import Image

from app import actions, db, executor, limits, main, site_ops
from app.banner import START
from tests.conftest import (
    ADMIN,
    EDITOR,
    PAGE,
    button_msg,
    git,
    llm_response,
    media_msg,
    signed_post,
    text_block,
    text_msg,
    tool_use,
    webhook_body,
)

PHONE = {
    "summary": "Update phone number",
    "edits": [{"path": "index.html", "replacements": [{"old": "555-0000", "new": "555-0100"}]}],
}


def send(env, *messages):
    return signed_post(env.client, webhook_body(*messages))


def propose_and_ask(edit_tool, args, action_id):
    return [
        llm_response(tool_use(edit_tool, args, "t1")),
        llm_response(tool_use("request_approval", {"action_id": action_id}, "t2")),
    ]


def texts(wa):
    return [m[2] for m in wa.sent if m[0] == "text"]


def test_text_change_flow_edit_approve_staging_link_then_admin_pr(
    site_env, wa, conn, site_origin, github
):
    main_before = site_origin.head("main")
    site_env.llm.responses = propose_and_ask("propose_site_edit", PHONE, 1)
    send(site_env, text_msg("m1", sender=EDITOR.phone, body="change the phone to 555-0100"))
    assert actions.get(conn, 1)["status"] == "AWAITING_APPROVAL"
    assert "555-0000" in site_origin.show("staging", "index.html")  # nothing pushed yet
    assert [m for m in wa.sent if m[0] == "buttons"][-1][3][0][0] == "approve:1"

    send(site_env, button_msg("approve:1", msg_id="b1", sender=EDITOR.phone))  # no model call
    assert "555-0100" in site_origin.show("staging", "index.html")
    assert site_origin.head("main") == main_before
    assert "Pushed to staging: https://staging.example.org/" in texts(wa)[-1]
    assert actions.get(conn, 1)["status"] == "DONE"

    # an editor cannot start the PR
    site_env.llm.responses = [
        llm_response(tool_use("request_approval", {"kind": "site_pr"}, "t3")),
        llm_response(text_block("Please ask an admin to publish it.")),
    ]
    send(site_env, text_msg("m2", sender=EDITOR.phone, body="publish"))
    assert not [a for a in conn.execute("SELECT * FROM pending_actions WHERE kind='site_pr'")]

    # an admin can, and the PR is only opened by the Approve tap
    site_env.llm.responses = [llm_response(tool_use("request_approval", {"kind": "site_pr"}, "t4"))]
    send(site_env, text_msg("m3", body="publish"))
    pr = conn.execute("SELECT id, status FROM pending_actions WHERE kind='site_pr'").fetchone()
    assert pr["status"] == "AWAITING_APPROVAL" and github.opened == []
    send(site_env, button_msg(f"approve:{pr['id']}", msg_id="b2"))
    assert len(github.opened) == 1 and "pull/7" in texts(wa)[-1]
    assert site_origin.head("main") == main_before  # still untouched: a person merges


def test_cancellation_banner_flow_all_pages_then_clear(site_env, wa, conn, site_origin):
    site_env.llm.responses = propose_and_ask(
        "set_banner", {"text": "Saturday's jumping is cancelled (too warm)"}, 1
    )
    send(site_env, text_msg("m1", body="cancel saturday, put up a banner"))
    send(site_env, button_msg("approve:1", msg_id="b1"))
    for page in ("index.html", "about.html"):
        assert START in site_origin.show("staging", page)
    assert START not in site_origin.show("main", "index.html")

    site_env.llm.responses = propose_and_ask("clear_banner", {}, 2)
    send(site_env, text_msg("m2", body="take the banner down"))
    send(site_env, button_msg("approve:2", msg_id="b2"))
    for page in ("index.html", "about.html"):
        assert site_origin.show("staging", page) == site_origin.show("main", page)


def test_new_page_flow(site_env, wa, conn, site_origin):
    page = PAGE.format(t="camp")
    args = {"summary": "Add camp page", "edits": [{"path": "press/camp.html", "content": page}]}
    site_env.llm.responses = propose_and_ask("propose_site_edit", args, 1)
    send(site_env, text_msg("m1", body="add a page for the camp"))
    send(site_env, button_msg("approve:1", msg_id="b1"))
    assert "<h1>camp</h1>" in site_origin.show("staging", "press/camp.html")
    assert "https://staging.example.org/press/camp.html" in texts(wa)[-1]


def test_image_swap_flow_with_whatsapp_media(site_env, wa, conn, site_origin):
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1500), (9, 9, 9)).save(buf, "JPEG")
    wa.add_media("img1", "image/jpeg", buf.getvalue())
    site_env.llm.responses = [llm_response(text_block("Got the photo."))]
    send(site_env, media_msg("image", "img1", msg_id="i1"))
    edit = {"summary": "New hero photo", "edits": [{"path": "images/hero.jpg", "media_id": 1}]}
    site_env.llm.responses = propose_and_ask("propose_site_edit", edit, 1)
    send(site_env, text_msg("m1", body="use this as the hero photo"))
    send(site_env, button_msg("approve:1", msg_id="b1"))
    size = git(
        site_origin.root, "--git-dir", site_origin.url, "cat-file", "-s", "staging:images/hero.jpg"
    )
    assert 0 < int(size) < 1024 * 1024  # processed: downscaled well under 1 MB
    assert actions.get(conn, 1)["status"] == "DONE"


def test_status_lists_site_actions(site_env, wa, conn):
    site_env.llm.responses = [
        llm_response(tool_use("propose_site_edit", PHONE)),
        llm_response(text_block("ok")),
    ]
    send(site_env, text_msg("m1", body="change the phone"))
    send(site_env, text_msg("m2", body="status"))
    assert "site_commit" in texts(wa)[-1] and "Update phone number" in texts(wa)[-1]


def test_cancel_all_cancels_site_actions_and_the_clone_stays_clean(site_env, wa, conn, site_origin):
    site_env.llm.responses = propose_and_ask("propose_site_edit", PHONE, 1)
    send(site_env, text_msg("m1", body="change the phone"))
    send(site_env, text_msg("m2", body="cancel all"))
    assert actions.get(conn, 1)["status"] == "CANCELLED"
    assert git(site_env.repo.dir, "status", "--porcelain") == ""
    send(site_env, button_msg("approve:1", msg_id="b1"))  # a stale tap does nothing
    assert "no longer active" in texts(wa)[-1]
    assert "555-0000" in site_origin.show("staging", "index.html")


def test_two_users_proposals_do_not_interfere_and_executions_serialise(
    site_env, site_settings, conn, wa, site_origin, buffer
):
    asyncio.run(site_env.repo.sync())
    db.ensure_user(conn, ADMIN)
    db.ensure_user(conn, EDITOR)
    ids = []
    for user, path, new in ((ADMIN, "index.html", "555-0111"), (EDITOR, "about.html", "555-0222")):
        p = site_ops.propose_edit(
            site_settings,
            site_env.repo,
            [{"path": path, "replacements": [{"old": "555-0000", "new": new}]}],
            f"Phone on {path}",
        )
        aid = actions.create(conn, user.phone, "site_commit", dict(p))
        actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")
        ids.append((user, aid))

    async def both():
        await asyncio.gather(
            *(
                executor.approve(site_settings, conn, wa, buffer, user, aid, site=site_env.repo)
                for user, aid in ids
            )
        )

    asyncio.run(both())
    assert "555-0111" in site_origin.show("staging", "index.html")
    assert "555-0222" in site_origin.show("staging", "about.html")
    assert [actions.get(conn, a)["status"] for _u, a in ids] == ["DONE", "DONE"]
    assert git(site_env.repo.dir, "status", "--porcelain") == ""


def test_site_services_exist_only_when_configured(site_settings):
    site, gh = main.build_site_services(site_settings)
    assert site is not None and gh is not None
    site_settings.github_token = ""
    assert main.build_site_services(site_settings) == (None, None)
    site_settings.github_token, site_settings.github_repo = "x", ""
    assert main.build_site_services(site_settings) == (None, None)


def test_old_proposal_images_are_cleaned_up(site_settings):
    base = site_ops.proposals_dir(site_settings)
    old, new = base / "aaaa", base / "bbbb"
    for d in (old, new):
        d.mkdir(parents=True)
        (d / "x.jpg").write_bytes(b"x")
    import os
    import time

    os.utime(old, (time.time() - 72 * 3600,) * 2)
    assert site_ops.cleanup_proposals(site_settings, max_age_hours=48) == 1
    assert not old.exists() and new.exists()


def test_a_capped_user_cannot_use_site_tools_either(site_env, site_settings, conn, wa):
    site_settings.daily_message_cap = 0
    send(site_env, text_msg("m1", body="change the phone"))
    assert site_env.llm.calls == [] and limits.MESSAGE_CAP_TEXT in texts(wa)[-1]


def test_typing_yes_approves_a_lone_waiting_site_change(site_env, wa, conn, site_origin):
    site_env.llm.responses = propose_and_ask("propose_site_edit", PHONE, 1)
    send(site_env, text_msg("m1", body="change the phone"))
    send(site_env, text_msg("m2", body="yes"))  # handled without the model
    assert "555-0100" in site_origin.show("staging", "index.html")
    assert actions.get(conn, 1)["status"] == "DONE"


def test_agent_sync_waits_for_the_site_lock(site_settings):
    from app.site_git import SITE_LOCK, SiteRepo

    async def scenario():
        repo = SiteRepo(site_settings)
        await SITE_LOCK.acquire()  # pretend the executor is mid-push
        task = asyncio.create_task(site_ops.ensure_synced(repo))
        await asyncio.sleep(0.3)
        waited = not task.done()
        SITE_LOCK.release()
        await task
        return waited

    assert asyncio.run(scenario()) is True
