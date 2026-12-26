"""M4 Task 1: SiteRepo, the git layer (real git against a local bare origin)."""

import asyncio
from pathlib import Path

import pytest

from app.site_git import SiteConflict, SiteError, SiteRepo
from tests.conftest import PAGE, SITE_TOKEN, git


def run(coro):
    return asyncio.run(coro)


def test_first_sync_clones_and_checks_out_staging(site_settings):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    clone = Path(site_settings.site_clone_dir)
    assert git(clone, "branch", "--show-current") == "staging"
    assert "index.html" in repo.list_files()


def test_sync_merges_main_when_staging_is_behind(site_settings, site_origin):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    site_origin.push("main", "press/new.html", PAGE.format(t="new"))
    run(repo.sync())
    assert repo.read("press/new.html") is not None


def test_sync_conflict_raises_and_leaves_clone_clean(site_settings, site_origin):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    site_origin.push("staging", "about.html", "staging version\n")
    site_origin.push("main", "about.html", "main version\n")
    with pytest.raises(SiteConflict):
        run(repo.sync())
    assert git(Path(site_settings.site_clone_dir), "status", "--porcelain") == ""


def test_read_list_search_only_see_tracked_files(site_settings):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    clone = Path(site_settings.site_clone_dir)
    (clone / "untracked.html").write_text("Phone: 555-0000 secret")
    assert "untracked.html" not in repo.list_files()
    assert repo.read("untracked.html") is None
    hits = repo.search("555-0000")
    assert any(p == "index.html" and "555-0000" in line for p, _n, line in hits)
    assert all(p != "untracked.html" for p, _n, _l in hits)
    assert repo.list_files("marketing-assets") == ["marketing-assets/x.html"]
    assert repo.blob_sha("index.html") and repo.blob_sha("nope.html") is None


def _change(content="<p>new</p>"):
    return [{"path": "about.html", "op": "modify", "content": PAGE.format(t="about") + content}]


def test_apply_and_push_commits_with_bot_identity_and_message(site_settings, site_origin):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    sha = run(repo.apply_and_push(_change(), "site: update about\n\nRequested by Sam via WhatsApp"))
    assert sha == site_origin.head("staging")
    log = git(
        site_origin.root,
        "--git-dir",
        site_origin.url,
        "log",
        "-1",
        "--format=%an|%ae|%B",
        "staging",
    )
    assert log.startswith(
        f"{site_settings.github_committer_name}|{site_settings.github_committer_email}|"
    )
    assert "Requested by Sam via WhatsApp" in log


def test_apply_and_push_updates_origin_staging_not_main(site_settings, site_origin):
    main_before = site_origin.head("main")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    run(repo.apply_and_push(_change(), "site: x\n\nRequested by Sam via WhatsApp"))
    assert site_origin.head("main") == main_before
    assert "<p>new</p>" in site_origin.show("staging", "about.html")


def test_apply_and_push_can_create_a_file_and_write_bytes(site_settings, site_origin):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    img = Path(site_settings.site_clone_dir).parent / "photo.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0JFIF")
    files = [
        {"path": "press/new.html", "op": "create", "content": PAGE.format(t="n")},
        {"path": "images/photo.jpg", "op": "image", "image_path": str(img)},
    ]
    run(repo.apply_and_push(files, "site: add\n\nRequested by Sam via WhatsApp"))
    assert "<h1>n</h1>" in site_origin.show("staging", "press/new.html")
    assert (
        git(
            site_origin.root,
            "--git-dir",
            site_origin.url,
            "cat-file",
            "-s",
            "staging:images/photo.jpg",
        )
        == "8"
    )


def test_push_rejected_resyncs_and_retries_once(site_settings, site_origin):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    site_origin.push("staging", "press/other.html", PAGE.format(t="o"))  # staging moves
    run(repo.apply_and_push(_change(), "site: x\n\nRequested by Sam via WhatsApp"))
    assert "<p>new</p>" in site_origin.show("staging", "about.html")
    assert "<h1>o</h1>" in site_origin.show("staging", "press/other.html")  # kept


def test_second_push_rejection_raises(site_settings, site_origin, monkeypatch):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    real = repo._git
    calls = {"push": 0}

    async def flaky(*args, **kw):
        if args and args[0] == "push":
            calls["push"] += 1
            raise SiteError("push rejected")
        return await real(*args, **kw)

    monkeypatch.setattr(repo, "_git", flaky)
    with pytest.raises(SiteError):
        run(repo.apply_and_push(_change(), "site: x\n\nRequested by Sam via WhatsApp"))
    assert calls["push"] == 2  # one retry, no more


def test_token_never_in_git_config_or_error_text(site_settings):
    # An https remote that refuses connections instantly: exercises the token path, no network.
    site_settings.site_remote_url = "https://127.0.0.1:1/owner/site.git"
    repo = SiteRepo(site_settings)
    with pytest.raises(SiteError) as e:
        run(repo.sync())
    assert SITE_TOKEN not in str(e.value)
    clone = Path(site_settings.site_clone_dir)
    for f in clone.rglob("config"):
        assert SITE_TOKEN not in f.read_text()


def test_token_not_in_config_after_successful_clone(site_settings):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    cfg = (Path(site_settings.site_clone_dir) / ".git" / "config").read_text()
    assert SITE_TOKEN not in cfg


def test_dirty_tree_refuses_to_continue(site_settings):
    repo = SiteRepo(site_settings)
    run(repo.sync())
    (Path(site_settings.site_clone_dir) / "index.html").write_text("local edit\n")
    with pytest.raises(SiteError, match="uncommitted"):
        run(repo.sync())


def test_reading_a_non_utf8_file_returns_none_instead_of_mangled_text(site_settings, site_origin):
    site_origin.push("staging", "images/a.jpg", "x")  # placeholder, then overwrite with bytes
    other = site_origin.root / "bin"
    git(site_origin.root, "clone", "-q", site_origin.url, str(other))
    git(other, "checkout", "-q", "staging")
    (other / "images" / "b.jpg").write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x80\x81\xfe")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "bin")
    git(other, "push", "-q", "origin", "staging")
    repo = SiteRepo(site_settings)
    run(repo.sync())
    assert repo.read("images/b.jpg") is None  # no exception, and never U+FFFD-mangled text
    assert "images/b.jpg" in repo.list_files()


def test_token_never_appears_in_log_output(site_settings, caplog, monkeypatch):
    """git can echo the remote URL or credentials in stderr; the scrubber must catch it."""
    import subprocess

    real = subprocess.run

    def leaky(cmd, **kw):
        r = real(cmd, **kw)
        if cmd[7:9] == ["fetch", "-q"] or "fetch" in cmd:
            r = subprocess.CompletedProcess(cmd, 1, "", f"fatal: bad credentials {SITE_TOKEN}")
        return r

    repo = SiteRepo(site_settings)
    run(repo.sync())  # a healthy first sync
    monkeypatch.setattr("app.site_git.subprocess.run", leaky)
    with caplog.at_level("DEBUG"), pytest.raises(SiteError) as e:
        run(repo.sync())
    assert SITE_TOKEN not in caplog.text and SITE_TOKEN not in str(e.value)
    assert "***" in caplog.text
