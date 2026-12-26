"""M4 Task 7: executing approved website actions (the only code that pushes or opens PRs)."""

import asyncio
import json
from datetime import timedelta

import pytest
from PIL import Image

from app import actions, db, executor, site_ops
from app.banner import START
from app.site_git import SiteRepo
from tests.conftest import ADMIN, EDITOR, PAGE, SITE_TOKEN, git

PHONE = [{"path": "index.html", "replacements": [{"old": "555-0000", "new": "555-0100"}]}]


@pytest.fixture
def repo(site_settings):
    r = SiteRepo(site_settings)
    asyncio.run(r.sync())
    return r


def texts(wa):
    return [m[2] for m in wa.sent if m[0] == "text"]


def awaiting(conn, settings, repo, owner=ADMIN, edits=None, summary="Update phone number"):
    db.ensure_user(conn, ADMIN)
    db.ensure_user(conn, EDITOR)
    p = site_ops.propose_edit(settings, repo, edits or PHONE, summary)
    aid = actions.create(conn, owner.phone, "site_commit", dict(p))
    assert actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")
    return aid


def approve(env, user, aid, repo=None, github=None, buffer=None):
    s, conn, wa = env
    asyncio.run(executor.approve(s, conn, wa, buffer, user, aid, site=repo, github=github))


@pytest.fixture
def env(site_settings, conn, wa):
    return site_settings, conn, wa


def test_approve_site_commit_pushes_to_staging_and_replies_with_url(env, repo, site_origin):
    s, conn, wa = env
    main_before = site_origin.head("main")
    aid = awaiting(conn, s, repo, owner=EDITOR)
    assert site_origin.head("staging") == git(
        repo.dir, "rev-parse", "origin/staging"
    )  # nothing yet
    approve(env, EDITOR, aid, repo)
    assert "555-0100" in site_origin.show("staging", "index.html")
    assert site_origin.head("main") == main_before
    assert actions.get(conn, aid)["status"] == "DONE"
    [row] = conn.execute("SELECT commit_sha, files, pr_url FROM website_changes").fetchall()
    assert row["commit_sha"] == site_origin.head("staging") and json.loads(row["files"]) == [
        "index.html"
    ]
    reply = texts(wa)[-1]
    assert "https://staging.example.org/" in reply and "publish" in reply
    log = git(
        site_origin.root, "--git-dir", site_origin.url, "log", "-1", "--format=%an|%B", "staging"
    )
    assert log.startswith(s.github_committer_name) and "Requested by Alex via WhatsApp" in log
    assert "site: Update phone number" in log


def test_reply_links_the_page_when_exactly_one_page_changed(env, repo):
    s, conn, wa = env
    edits = [{"path": "about.html", "replacements": [{"old": "555-0000", "new": "555-0100"}]}]
    approve(env, ADMIN, awaiting(conn, s, repo, edits=edits), repo)
    assert "https://staging.example.org/about.html" in texts(wa)[-1]


def test_double_tap_pushes_once(env, repo, site_origin):
    s, conn, wa = env
    aid = awaiting(conn, s, repo)
    approve(env, ADMIN, aid, repo)
    head = site_origin.head("staging")
    approve(env, ADMIN, aid, repo)
    assert site_origin.head("staging") == head
    assert "no longer active" in texts(wa)[-1]
    assert conn.execute("SELECT COUNT(*) FROM website_changes").fetchone()[0] == 1


def test_someone_elses_action_is_stale_for_a_non_admin(env, repo, site_origin):
    s, conn, wa = env
    aid = awaiting(conn, s, repo, owner=ADMIN)
    before = site_origin.head("staging")
    approve(env, EDITOR, aid, repo)
    assert site_origin.head("staging") == before and "no longer active" in texts(wa)[-1]


def test_expired_site_commit_cannot_be_approved(env, repo, site_origin):
    s, conn, wa = env
    aid = awaiting(conn, s, repo)
    past = db.iso(db.now() - timedelta(hours=1))
    conn.execute("UPDATE pending_actions SET expires_at=? WHERE id=?", (past, aid))
    conn.commit()
    before = site_origin.head("staging")
    approve(env, ADMIN, aid, repo)
    assert site_origin.head("staging") == before and "no longer active" in texts(wa)[-1]


def test_stale_proposal_is_refused_when_the_file_changed_on_staging(env, repo, site_origin):
    s, conn, wa = env
    aid = awaiting(conn, s, repo)
    theirs = site_origin.push(
        "staging", "index.html", PAGE.format(t="index.html").replace("555-0000", "555-9999")
    )
    approve(env, ADMIN, aid, repo)
    assert site_origin.head("staging") == theirs  # we did not overwrite their change
    assert actions.get(conn, aid)["status"] == "FAILED"
    assert "changed on staging" in texts(wa)[-1]


def test_unrelated_staging_change_does_not_block_the_push(env, repo, site_origin):
    s, conn, _wa = env
    aid = awaiting(conn, s, repo)
    site_origin.push("staging", "press/other.html", PAGE.format(t="o"))
    approve(env, ADMIN, aid, repo)
    assert "555-0100" in site_origin.show("staging", "index.html")
    assert "<h1>o</h1>" in site_origin.show("staging", "press/other.html")


def test_merge_conflict_with_main_fails_safely_and_asks_for_an_admin(env, repo, site_origin):
    s, conn, wa = env
    aid = awaiting(conn, s, repo)
    site_origin.push("staging", "styles.css", "staging side\n")
    site_origin.push("main", "styles.css", "main side\n")
    before = site_origin.head("staging")
    approve(env, ADMIN, aid, repo)
    assert actions.get(conn, aid)["status"] == "FAILED"
    assert site_origin.head("staging") == before and "admin" in texts(wa)[-1].lower()
    assert git(repo.dir, "status", "--porcelain") == ""


def test_guardrails_are_rechecked_at_execution(env, repo, site_origin):
    s, conn, _wa = env
    aid = awaiting(conn, s, repo)
    a = actions.get(conn, aid)
    a["payload"]["files"][0]["path"] = "notes.md"  # a tampered payload
    a["payload"]["files"][0]["base_sha"] = None
    conn.execute("UPDATE pending_actions SET payload=? WHERE id=?", (json.dumps(a["payload"]), aid))
    conn.commit()
    before = site_origin.head("staging")
    approve(env, ADMIN, aid, repo)
    assert site_origin.head("staging") == before and actions.get(conn, aid)["status"] == "FAILED"


def test_site_commit_without_a_configured_site_says_so(env, repo):
    s, conn, wa = env
    aid = awaiting(conn, s, repo)
    approve(env, ADMIN, aid, repo=None)
    assert "set up" in texts(wa)[-1] and actions.get(conn, aid)["status"] == "AWAITING_APPROVAL"


def make_pr_action(conn, owner=ADMIN, commit_ids=(1,)):
    db.ensure_user(conn, owner)
    aid = actions.create(
        conn,
        owner.phone,
        "site_pr",
        {"commit_action_ids": list(commit_ids), "summary": "Update phone number"},
    )
    assert actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")
    return aid


def test_editor_cannot_approve_a_site_pr(env, repo, github):
    s, conn, wa = env
    c = awaiting(conn, s, repo)
    approve(env, ADMIN, c, repo)
    pr = make_pr_action(conn, owner=EDITOR, commit_ids=(c,))
    approve(env, EDITOR, pr, repo, github)
    assert github.opened == [] and "admin" in texts(wa)[-1].lower()
    assert actions.get(conn, pr)["status"] == "AWAITING_APPROVAL"


def test_admin_site_pr_opens_one_pr_with_a_useful_body(env, repo, github):
    s, conn, wa = env
    c = awaiting(conn, s, repo, owner=EDITOR)
    approve(env, EDITOR, c, repo)
    pr = make_pr_action(conn, commit_ids=(c,))
    approve(env, ADMIN, pr, repo, github)
    [opened] = github.opened
    assert (opened["head"], opened["base"]) == ("staging", "main")
    assert "Update phone number" in opened["title"]
    for needle in (
        "Update phone number",
        "index.html",
        "https://staging.example.org",
        "Alex",
        "Sam",
    ):
        assert needle in opened["body"], needle
    assert "https://github.com/owner/site/pull/7" in texts(wa)[-1]
    assert actions.get(conn, pr)["status"] == "DONE"
    assert (
        conn.execute("SELECT pr_url FROM website_changes").fetchone()["pr_url"].endswith("/pull/7")
    )


def test_existing_open_pr_is_reused_not_duplicated(env, repo, github):
    s, conn, wa = env
    c = awaiting(conn, s, repo)
    approve(env, ADMIN, c, repo)
    github.existing = {"html_url": "https://github.com/owner/site/pull/2", "number": 2}
    pr = make_pr_action(conn, commit_ids=(c,))
    approve(env, ADMIN, pr, repo, github)
    assert github.opened == [] and "pull/2" in texts(wa)[-1]
    assert actions.get(conn, pr)["status"] == "DONE"


def test_github_failure_marks_failed_and_never_leaks_the_token(env, repo, github):
    s, conn, wa = env
    c = awaiting(conn, s, repo)
    approve(env, ADMIN, c, repo)
    github.fail = True
    pr = make_pr_action(conn, commit_ids=(c,))
    approve(env, ADMIN, pr, repo, github)
    assert actions.get(conn, pr)["status"] == "FAILED"
    assert "rejected" in texts(wa)[-1]
    assert all(SITE_TOKEN not in t for t in texts(wa))


def test_banner_set_then_clear_roundtrips_through_the_executor(env, repo, site_origin):
    s, conn, _wa = env
    originals = {n: site_origin.show("staging", n) for n in ("index.html", "about.html")}
    db.ensure_user(conn, ADMIN)
    p = site_ops.propose_banner(s, repo, "Saturday is cancelled", "https://example.org/x")
    a1 = actions.create(conn, ADMIN.phone, "site_commit", dict(p))
    actions.transition(conn, a1, "DRAFTING", "AWAITING_APPROVAL")
    approve(env, ADMIN, a1, repo)
    for n in originals:
        assert START in site_origin.show("staging", n)
    asyncio.run(repo.sync())
    p = site_ops.propose_clear_banner(s, repo)
    a2 = actions.create(conn, ADMIN.phone, "site_commit", dict(p))
    actions.transition(conn, a2, "DRAFTING", "AWAITING_APPROVAL")
    approve(env, ADMIN, a2, repo)
    for n, text in originals.items():
        assert site_origin.show("staging", n) == text


def test_image_is_pushed_and_the_proposal_file_is_cleaned_up(env, repo, site_origin, tmp_path):
    s, conn, _wa = env
    src = tmp_path / "up.bin"
    Image.new("RGB", (2400, 1200), (5, 5, 5)).save(src, "JPEG")
    db.ensure_user(conn, ADMIN)
    p = site_ops.propose_edit(
        s, repo, [{"path": "images/hero.jpg", "media_id": 1}], "Hero", {1: src}
    )
    img_path = p["files"][0]["image_path"]
    aid = actions.create(conn, ADMIN.phone, "site_commit", dict(p))
    actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")
    approve(env, ADMIN, aid, repo)
    size = git(
        site_origin.root, "--git-dir", site_origin.url, "cat-file", "-s", "staging:images/hero.jpg"
    )
    assert int(size) > 0 and actions.get(conn, aid)["status"] == "DONE"
    from pathlib import Path

    assert not Path(img_path).exists()
