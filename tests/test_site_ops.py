"""M4 Task 5: building and re-checking site proposals (read-only on the clone)."""

import asyncio
from pathlib import Path

import pytest
from PIL import Image

from app import site_ops
from app.banner import START, set_banner
from app.site_git import SiteError, SiteRepo
from app.site_guard import GuardError
from app.site_ops import ProposalError, propose_banner, propose_clear_banner, propose_edit
from tests.conftest import PAGE, git


@pytest.fixture
def repo(site_settings):
    r = SiteRepo(site_settings)
    asyncio.run(r.sync())
    return r


def dirty(site_settings):
    return git(Path(site_settings.site_clone_dir), "status", "--porcelain")


def page(t="index.html", phone="555-0000"):
    return PAGE.format(t=t).replace("555-0000", phone)


def edit_phone(repo, settings, path="index.html", phone="555-0100"):
    return propose_edit(
        settings, repo, [{"path": path, "content": page(path, phone)}], "Update phone number"
    )


def test_propose_edit_returns_diff_and_leaves_clone_clean(site_settings, repo):
    p = edit_phone(repo, site_settings)
    assert p["summary"] == "Update phone number" and p["banner"] is None
    assert "- <p>Phone: 555-0000</p>" in p["diff"] and "+ <p>Phone: 555-0100</p>" in p["diff"]
    assert p["lines_changed"] == 2
    assert dirty(site_settings) == ""


def test_propose_edit_records_op_content_and_base_sha(site_settings, repo):
    f = edit_phone(repo, site_settings)["files"][0]
    assert f["op"] == "modify" and f["path"] == "index.html"
    assert f["base_sha"] == repo.blob_sha("index.html") and "555-0100" in f["content"]


def test_propose_new_page_marks_create_and_checks_html(site_settings, repo):
    p = propose_edit(
        site_settings, repo, [{"path": "press/new.html", "content": page("new")}], "Add page"
    )
    f = p["files"][0]
    assert f["op"] == "create" and f["base_sha"] is None and "new page" in p["diff"]
    with pytest.raises(GuardError):
        propose_edit(
            site_settings, repo, [{"path": "press/frag.html", "content": "<p>x</p>"}], "Bad"
        )


def test_propose_rejects_out_of_scope_path_oversize_and_noop(site_settings, repo):
    with pytest.raises(GuardError):
        propose_edit(site_settings, repo, [{"path": "notes.md", "content": "x"}], "x")
    big = page().replace("</body>", "<p>x</p>\n" * 400 + "</body>")
    with pytest.raises(GuardError, match="300"):
        propose_edit(site_settings, repo, [{"path": "index.html", "content": big}], "x")
    with pytest.raises(ProposalError, match="already"):
        propose_edit(site_settings, repo, [{"path": "index.html", "content": page()}], "x")
    with pytest.raises(ProposalError):
        propose_edit(site_settings, repo, [], "nothing")


def make_photo(path: Path, ext="JPEG"):
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    Image.new("RGB", (3000, 1500), (10, 20, 30)).save(
        path, ext, exif=exif.tobytes() if ext == "JPEG" else None
    )
    return path


def test_propose_image_processes_and_places_under_images(site_settings, repo, tmp_path):
    src = make_photo(tmp_path / "upload.bin")
    p = propose_edit(
        site_settings,
        repo,
        [{"path": "images/hero.jpg", "media_id": 7}],
        "New hero photo",
        media={7: src},
    )
    f = p["files"][0]
    assert f["op"] == "image" and f["path"] == "images/hero.jpg" and f["content"] is None
    out = Path(f["image_path"])
    assert out.is_file() and out != src
    with Image.open(out) as im:
        assert im.width == site_settings.site_image_max_width and len(im.getexif()) == 0
    assert "image" in p["diff"] and "1600" in p["diff"]
    assert dirty(site_settings) == ""


def test_propose_image_errors(site_settings, repo, tmp_path):
    src = make_photo(tmp_path / "up.bin")
    with pytest.raises(ProposalError, match="media"):
        propose_edit(site_settings, repo, [{"path": "images/a.jpg", "media_id": 99}], "x", media={})
    with pytest.raises(ProposalError, match="\\.png"):  # extension must match the real type
        propose_edit(
            site_settings, repo, [{"path": "images/a.png", "media_id": 1}], "x", media={1: src}
        )
    with pytest.raises(GuardError):  # outside the editable paths
        propose_edit(
            site_settings,
            repo,
            [{"path": "marketing-assets/a.jpg", "media_id": 1}],
            "x",
            media={1: src},
        )


def test_propose_banner_touches_exactly_configured_pages_that_exist(site_settings, repo):
    p = propose_banner(site_settings, repo, "Saturday is cancelled", None)
    assert sorted(f["path"] for f in p["files"]) == ["about.html", "index.html"]  # others missing
    assert p["banner"] == "set" and all(START in f["content"] for f in p["files"])
    assert any("brew-ski-fest.html" in n for n in p["notes"])
    assert dirty(site_settings) == ""


def test_propose_banner_reports_pages_already_up_to_date(site_settings, repo, site_origin):
    site_origin.push("staging", "index.html", set_banner(page("index.html"), "Hello"))
    asyncio.run(repo.sync())
    p = propose_banner(site_settings, repo, "Hello", None)
    assert [f["path"] for f in p["files"]] == ["about.html"]
    assert any("index.html" in n and "already" in n for n in p["notes"])


def test_propose_banner_with_nothing_to_do_is_an_error(site_settings, repo, site_origin):
    for name in ("index.html", "about.html"):
        site_origin.push("staging", name, set_banner(page(name), "Hello"))
    asyncio.run(repo.sync())
    with pytest.raises(ProposalError, match="already"):
        propose_banner(site_settings, repo, "Hello", None)


def test_propose_clear_banner_only_pages_that_have_one_and_errors_if_none(
    site_settings, repo, site_origin
):
    with pytest.raises(ProposalError, match="no banner"):
        propose_clear_banner(site_settings, repo)
    site_origin.push("staging", "index.html", set_banner(page("index.html"), "Hello"))
    asyncio.run(repo.sync())
    p = propose_clear_banner(site_settings, repo)
    assert [f["path"] for f in p["files"]] == ["index.html"] and p["banner"] == "clear"
    assert START not in p["files"][0]["content"]


def test_recheck_detects_file_changed_since_proposal(site_settings, repo, site_origin):
    p = edit_phone(repo, site_settings)
    site_origin.push("staging", "index.html", page("index.html", "555-9999"))
    asyncio.run(repo.sync())
    with pytest.raises(SiteError, match="changed on staging"):
        site_ops.recheck(site_settings, repo, p)


def test_recheck_passes_when_unrelated_file_changed(site_settings, repo, site_origin):
    p = edit_phone(repo, site_settings)
    site_origin.push("staging", "about.html", page("about.html", "555-1234"))
    asyncio.run(repo.sync())
    site_ops.recheck(site_settings, repo, p)


def test_recheck_create_fails_if_path_now_exists(site_settings, repo, site_origin):
    p = propose_edit(site_settings, repo, [{"path": "press/new.html", "content": page("n")}], "Add")
    site_origin.push("staging", "press/new.html", page("someone else"))
    asyncio.run(repo.sync())
    with pytest.raises(SiteError, match="already exists"):
        site_ops.recheck(site_settings, repo, p)


def test_recheck_reapplies_guardrails(site_settings, repo):
    p = edit_phone(repo, site_settings)
    p["files"][0]["path"] = "notes.md"  # a tampered payload
    p["files"][0]["base_sha"] = repo.blob_sha("notes.md")
    with pytest.raises(GuardError):
        site_ops.recheck(site_settings, repo, p)


def test_render_diff_is_trimmed_with_a_count():
    changes = [{"path": "a.html", "old": "x\n" * 100, "new": "y\n" * 100, "is_image": False}]
    out = site_ops.render_diff(changes, max_lines=10)
    assert len(out.splitlines()) <= 12 and "more line" in out


def test_same_path_twice_in_one_change_is_rejected(site_settings, repo):
    edits = [
        {"path": "index.html", "content": page("index.html", "555-0100")},
        {"path": "./index.html", "content": page("index.html", "555-0200")},
    ]
    with pytest.raises(ProposalError, match="twice"):
        propose_edit(site_settings, repo, edits, "x")


def replace(path, *pairs):
    return {"path": path, "replacements": [{"old": o, "new": n} for o, n in pairs]}


def test_replacements_edit_changes_only_the_matched_text(site_settings, repo):
    p = propose_edit(
        site_settings, repo, [replace("index.html", ("555-0000", "555-0100"))], "Phone"
    )
    f = p["files"][0]
    assert f["op"] == "modify" and f["content"] == page("index.html", "555-0100")
    assert p["lines_changed"] == 2 and f["base_sha"] == repo.blob_sha("index.html")


def test_several_replacements_apply_in_order(site_settings, repo):
    p = propose_edit(
        site_settings,
        repo,
        [replace("index.html", ("555-0000", "555-0100"), ("555-0100", "555-0200"))],
        "Phone",
    )
    assert "555-0200" in p["files"][0]["content"]


def test_replacement_text_must_be_found_exactly_once(site_settings, repo):
    with pytest.raises(ProposalError, match="couldn't find"):
        propose_edit(site_settings, repo, [replace("index.html", ("nope", "x"))], "x")
    with pytest.raises(ProposalError, match="3 times"):
        propose_edit(site_settings, repo, [replace("index.html", ("index.html", "x"))], "x")
    with pytest.raises(ProposalError, match="empty"):
        propose_edit(site_settings, repo, [replace("index.html", ("", "x"))], "x")


def test_replacements_on_a_missing_page_are_refused(site_settings, repo):
    with pytest.raises(ProposalError, match="doesn't exist"):
        propose_edit(site_settings, repo, [replace("press/none.html", ("a", "b"))], "x")
