"""Fixes from the whole-branch review of M4: byte-exact edits, clean failure, symlinks, guard bypasses."""

import asyncio
import os
import subprocess

import pytest
from pydantic import ValidationError

from app import site_git
from app.config import Settings
from app.site_git import SiteError, SiteRepo
from app.site_guard import GuardError, check_changes
from app.site_ops import ProposalError, propose_banner, propose_edit, recheck
from tests.conftest import PAGE, SITE_TOKEN, git


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def repo(site_settings):
    r = SiteRepo(site_settings)
    run(r.sync())
    return r


def phone(path="index.html"):
    return [{"path": path, "replacements": [{"old": "555-0000", "new": "555-0100"}]}]


# ---- 1. byte-exact reads and writes


def test_crlf_page_edit_changes_only_the_edited_line(site_settings, site_origin):
    crlf = PAGE.format(t="index.html").replace("\n", "\r\n")
    site_origin.push("staging", "index.html", crlf)
    repo = SiteRepo(site_settings)
    run(repo.sync())
    p = propose_edit(site_settings, repo, phone(), "Phone")
    assert p["lines_changed"] == 2 and "\r\n" in p["files"][0]["content"]
    run(repo.apply_and_push(p["files"], "site: phone\n\nRequested by Sam via WhatsApp"))
    raw = site_origin.raw("staging", "index.html")
    assert raw.count(b"\r\n") == crlf.count("\r\n") and b"555-0100" in raw
    stat = git(
        site_origin.root, "--git-dir", site_origin.url, "diff", "--numstat", "staging~1", "staging"
    )
    assert stat.split()[:2] == ["1", "1"]  # one line added, one removed: not the whole file


def test_non_utf8_page_is_refused_not_mangled(site_settings, site_origin):
    site_origin.push_bytes(
        "staging", "press/old.html", b"<html><head></head><body>caf\xe9</body></html>"
    )
    repo = SiteRepo(site_settings)
    run(repo.sync())
    assert repo.read("press/old.html") is None
    with pytest.raises(ProposalError, match="text"):
        propose_edit(
            site_settings,
            repo,
            [{"path": "press/old.html", "replacements": [{"old": "caf", "new": "x"}]}],
            "x",
        )


# ---- 2. a failed apply leaves the clone clean and usable


def test_failed_write_cleans_the_clone_so_later_syncs_work(site_settings, repo, site_origin):
    files = [
        {"path": "about.html", "op": "modify", "content": PAGE.format(t="about") + "<p>x</p>"},
        {
            "path": "index.html/x.html",
            "op": "create",
            "content": PAGE.format(t="x"),
        },  # parent is a file
    ]
    before = site_origin.head("staging")
    with pytest.raises(SiteError):
        run(repo.apply_and_push(files, "site: x\n\nRequested by Sam via WhatsApp"))
    assert git(repo.dir, "status", "--porcelain") == ""
    run(repo.sync())  # not blocked by "uncommitted changes"
    assert site_origin.head("staging") == before


def test_proposing_a_page_under_a_file_or_on_a_directory_is_refused(site_settings, repo):
    for path in ("index.html/x.html", "press"):
        with pytest.raises((ProposalError, GuardError)):
            propose_edit(
                site_settings,
                repo,
                [{"path": path, "content": PAGE.format(t="x")}],
                "x",
            )


# ---- 3. symlinks


def test_edit_through_a_tracked_symlink_is_refused(site_settings, site_origin):
    site_origin.push_symlink("staging", "press/notes.html", "../notes.md")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    with pytest.raises(ProposalError, match="plain text|link"):
        propose_edit(
            site_settings, repo, [{"path": "press/notes.html", "content": PAGE.format(t="x")}], "x"
        )


def test_edit_inside_a_symlinked_directory_is_refused(site_settings, site_origin):
    site_origin.push_symlink("staging", "jnc27", "marketing-assets")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    with pytest.raises(ProposalError, match="link"):
        propose_edit(
            site_settings, repo, [{"path": "jnc27/x.html", "content": PAGE.format(t="x")}], "x"
        )


def test_applying_through_a_symlink_never_writes_the_target(site_settings, site_origin):
    site_origin.push_symlink("staging", "press/notes.html", "../notes.md")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    files = [
        {"path": "press/notes.html", "op": "modify", "content": "pwned\n"}
    ]  # a tampered payload
    with pytest.raises(SiteError, match="link"):
        run(repo.apply_and_push(files, "site: x\n\nRequested by Sam via WhatsApp"))
    assert (repo.dir / "notes.md").read_text() == "internal notes\n"
    assert git(repo.dir, "status", "--porcelain") == ""


def test_recheck_refuses_symlinks(site_settings, site_origin):
    site_origin.push_symlink("staging", "press/notes.html", "../notes.md")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    payload = {
        "files": [
            {
                "path": "press/notes.html",
                "op": "modify",
                "content": "x",
                "base_sha": repo.blob_sha("press/notes.html"),
            }
        ]
    }
    with pytest.raises(SiteError, match="link"):
        recheck(site_settings, repo, payload)


def test_banner_skips_a_symlinked_page_instead_of_failing(site_settings, site_origin):
    site_origin.push_symlink("staging", "privacy.html", "index.html")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    p = propose_banner(site_settings, repo, "Closed", None)
    assert "privacy.html" not in [f["path"] for f in p["files"]]
    assert any("privacy.html" in n for n in p["notes"])


# ---- 4. the no-script rule cannot be dodged with markup tricks

BYPASSES = [
    "<img/onerror=alert(1) src=x>",
    '<a href="jav&#x61;script:alert(1)">x</a>',
    '<a href="java&#9;script:alert(1)">x</a>',
    '<a href="  JaVaScRiPt:alert(1)">x</a>',
    '<meta http-equiv="refresh" content="0;url=https://evil.example">',
    '<iframe src="https://evil.example"></iframe>',
    '<form action="https://evil.example"><input name=a></form>',
    '<base href="https://evil.example/">',
    '<a href="data:text/html;base64,AAAA">x</a>',
    "<object data=x></object>",
    "<svg onload=alert(1)></svg>",
]


@pytest.mark.parametrize("added", BYPASSES)
def test_markup_tricks_are_refused(site_settings, added):
    old = PAGE.format(t="x")
    new = old.replace("<h1>", added + "\n<h1>")
    with pytest.raises(GuardError, match="script"):
        check_changes(
            site_settings, [{"path": "index.html", "old": old, "new": new, "is_image": False}]
        )


def test_existing_frames_stay_editable_but_new_ones_do_not(site_settings):
    old = PAGE.format(t="x").replace(
        "<h1>", '<iframe src="https://live.example/stream"></iframe>\n<h1>'
    )
    ok = old.replace("555-0000", "555-0100")
    check_changes(site_settings, [{"path": "index.html", "old": old, "new": ok, "is_image": False}])
    two = old.replace("<h1>", '<iframe src="https://evil.example"></iframe>\n<h1>')
    with pytest.raises(GuardError):
        check_changes(
            site_settings, [{"path": "index.html", "old": old, "new": two, "is_image": False}]
        )
    with pytest.raises(GuardError):  # a brand new page may not carry one either
        check_changes(
            site_settings, [{"path": "press/n.html", "old": None, "new": old, "is_image": False}]
        )


# ---- 6. never push main


def test_staging_and_main_branches_must_differ():
    base = {
        "whatsapp_phone_number_id": "1",
        "whatsapp_access_token": "t",
        "whatsapp_app_secret": "s",
        "whatsapp_verify_token": "v",
        "_env_file": None,
    }
    Settings(**base)
    with pytest.raises(ValidationError, match="differ"):
        Settings(**base, github_staging_branch="main", github_main_branch="main")


# ---- 7. the retry path re-checks creates and images too


def test_apply_refuses_to_create_over_a_file_that_appeared(site_settings, site_origin):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    site_origin.push("staging", "press/new.html", PAGE.format(t="theirs"))
    run(repo.sync())
    files = [
        {
            "path": "press/new.html",
            "op": "create",
            "content": PAGE.format(t="mine"),
            "base_sha": None,
        }
    ]
    with pytest.raises(SiteError, match="already exists"):
        run(repo.apply_and_push(files, "site: x\n\nRequested by Sam via WhatsApp"))
    assert "theirs" in site_origin.show("staging", "press/new.html")


# ---- the askpass helper really answers git's prompts (the token test above never reached it)


def test_askpass_script_answers_git_prompts_without_containing_the_token(tmp_path):
    script = site_git.write_askpass(tmp_path / "askpass.sh")
    assert os.access(script, os.X_OK) and SITE_TOKEN not in script.read_text()
    env = {**os.environ, "SITE_GIT_TOKEN": SITE_TOKEN}

    def ask(prompt):
        return subprocess.run(
            [str(script), prompt], check=False, env=env, capture_output=True, text=True
        ).stdout.strip()

    assert ask("Username for 'https://github.com': ") == "x-access-token"
    assert ask("Password for 'https://x-access-token@github.com': ") == SITE_TOKEN
