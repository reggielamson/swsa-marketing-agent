"""M4 Task 2: guardrails for website edits."""

import pytest

from app.site_guard import GuardError, changed_lines, check_changes, check_html, check_path
from tests.conftest import PAGE


@pytest.mark.parametrize(
    "path",
    [
        "../index.html",
        "/etc/passwd",
        ".git/config",
        ".github/workflows/x.yml",
        ".claude/settings.json",
        ".env",
        ".env.local",
        "CLAUDE.md",
        "notes.md",
        "marketing-assets/x.html",
        "index.html/../.git/HEAD",
        "INDEX.HTML",
        ".GIT/config",
        "a\x00b.html",
        "press\\x.html",
        "",
        "   ",
        ".htaccess",
        "secrets.key",
        "sheet.xlsx",
        "deep/dir/page.html",  # not in the allowlist
        "script.js",
        "page.php",
        "press/../index.html",  # inside an allowed prefix, but climbs out of it
        "images/../../x.html",
        "press/Page.html",  # allowed prefix, but mixed case
        "images/Photo.JPG",
    ],
)
def test_blocked_and_traversal_paths_refused(settings, path):
    with pytest.raises(GuardError):
        check_path(settings, path)


@pytest.mark.parametrize(
    "path,expected",
    [
        ("index.html", "index.html"),
        ("./about.html", "about.html"),
        ("press/x.html", "press/x.html"),
        ("press//x.html", "press/x.html"),
        ("jnc27/a.html", "jnc27/a.html"),
        ("images/a.jpg", "images/a.jpg"),
        ("styles.css", "styles.css"),
    ],
)
def test_allowed_paths_normalised(settings, path, expected):
    assert check_path(settings, path) == expected


def change(path="index.html", old="a\n", new="b\n", is_image=False):
    return {"path": path, "old": old, "new": new, "is_image": is_image}


def test_more_than_10_files_refused(settings):
    changes = [change(f"press/p{i}.html", None, PAGE.format(t=i)) for i in range(11)]
    with pytest.raises(GuardError, match="split"):
        check_changes(settings, changes)
    check_changes(settings, changes[:10])


def test_over_300_changed_lines_refused(settings):
    big = "".join(f"<p>{i}</p>\n" for i in range(200))
    page = PAGE.format(t="x")
    with pytest.raises(GuardError, match="300"):
        check_changes(
            settings, [change("index.html", page, page.replace("</body>", big + "</body>") + big)]
        )


def test_changed_lines_counts_adds_and_removes():
    assert changed_lines("a\nb\n", "a\nc\n") == 2
    assert changed_lines(None, "x\ny\n") == 2
    assert changed_lines("a\n", "a\n") == 0


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_" + "a" * 36,
        "github_pat_" + "b" * 40,
        "sk-ant-api03-" + "c" * 30,
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "token = '" + "d" * 40 + "'",
        "-----BEGIN RSA PRIVATE KEY-----",
    ],
)
def test_secret_like_added_lines_refused(settings, secret):
    old = PAGE.format(t="x")
    new = old.replace("<p>Phone: 555-0000</p>", f"<p>{secret}</p>")
    with pytest.raises(GuardError, match="secret"):
        check_changes(settings, [change("index.html", old, new)])


def test_secret_already_present_does_not_count_as_added(settings):
    secret = "ghp_" + "a" * 36
    old = PAGE.format(t="x").replace("<h1>", f"<h2>{secret}</h2>\n<h1>")
    new = old.replace("555-0000", "555-0100")  # a different line changes
    check_changes(settings, [change("index.html", old, new)])


@pytest.mark.parametrize(
    "added",
    ["<script>alert(1)</script>", '<a href="javascript:x()">y</a>', "<img src=x onerror=alert(1)>"],
)
def test_script_and_inline_handlers_refused(settings, added):
    old = PAGE.format(t="x")
    with pytest.raises(GuardError, match="script"):
        check_changes(settings, [change("index.html", old, old.replace("<h1>", added + "<h1>"))])


def test_html_must_keep_nav_and_footer_and_balance():
    old = PAGE.format(t="x")
    with pytest.raises(GuardError):
        check_html(old, old.replace("<nav><a href='index.html'>Home</a></nav>", ""))
    with pytest.raises(GuardError):
        check_html(old, old.replace("<footer>SWSA</footer>", ""))
    with pytest.raises(GuardError):
        check_html(old, old.replace("</body>", ""))
    check_html(old, old.replace("555-0000", "555-0100"))


def test_page_without_nav_is_fine():
    old = "<html><head></head><body><p>a</p></body></html>"
    check_html(old, old.replace("<p>a</p>", "<p>b</p>"))


def test_new_page_must_have_html_head_body():
    check_html(None, PAGE.format(t="n"))
    with pytest.raises(GuardError):
        check_html(None, "<p>just a fragment</p>")
    with pytest.raises(GuardError):
        check_html(None, "<html><body>no head</body></html>")


def test_images_need_image_extension(settings):
    check_changes(settings, [change("images/a.jpg", None, None, is_image=True)])
    with pytest.raises(GuardError):
        check_changes(settings, [change("images/a.html", None, None, is_image=True)])
    with pytest.raises(GuardError):
        check_changes(settings, [change("images/a.png", None, "text", is_image=False)])


def test_non_image_text_must_be_html_or_css(settings):
    with pytest.raises(GuardError):
        check_changes(settings, [change("images/a.svg", None, "<svg/>")])


def test_marketing_assets_stay_blocked_even_if_the_allowlist_includes_them(settings):
    settings.site_editable_paths = "*.html,marketing-assets/**"
    with pytest.raises(GuardError):
        check_path(settings, "marketing-assets/x.html")
    assert check_path(settings, "index.html") == "index.html"
