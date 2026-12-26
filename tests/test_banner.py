"""M4 Task 4: deterministic banner insert/remove."""

import re

import pytest

from app.banner import END, START, BannerError, clear_banner, has_banner, set_banner
from tests.conftest import PAGE

PAGES = [
    PAGE.format(t="x"),
    "<html><head></head><body><p>hi</p></body></html>",  # no newline after <body>
    '<HTML><HEAD></HEAD><BODY class="a b" onload="f(1>0)">\n<p>hi</p></BODY></HTML>',
    "<html><body\n   id='x'>\n\n\n<p>hi</p></body></html>",
]


@pytest.mark.parametrize("page", PAGES)
def test_set_inserts_block_right_after_opening_body_tag(page):
    m = re.search(r"(?is)<body\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", page)
    out = set_banner(page, "Saturday's jumping is cancelled")
    block_start, block_end = out.index(START), out.index(END) + len(END)
    assert out[: m.end()] == page[: m.end()]  # everything up to and including <body ...> unchanged
    assert out[m.end()] == "\n" and m.end() + 1 == block_start
    assert out[block_end:] == page[m.end() :]  # everything after is the original page
    assert has_banner(out) and out.count(START) == 1 and out.count(END) == 1


@pytest.mark.parametrize("page", PAGES)
def test_set_twice_replaces_not_duplicates(page):
    once = set_banner(page, "First")
    twice = set_banner(once, "Second")
    assert twice.count(START) == 1 and "Second" in twice and "First" not in twice
    assert set_banner(once, "First") == once  # idempotent


@pytest.mark.parametrize("page", PAGES)
def test_clear_restores_original_exactly(page):
    assert clear_banner(set_banner(page, "Closed today", "https://example.org/x")) == page


def test_clear_on_page_without_banner_is_noop():
    p = PAGES[0]
    assert clear_banner(p) == p and not has_banner(p)


def test_page_without_body_raises():
    with pytest.raises(BannerError, match="body"):
        set_banner("<html><p>no body</p></html>", "x")


def test_text_is_escaped():
    out = set_banner(PAGES[0], '<script>alert("x")</script> & more')
    assert "<script" not in out
    assert "&lt;script&gt;" in out and "&amp; more" in out and "&quot;x&quot;" in out


def test_link_is_escaped_and_quoted():
    out = set_banner(PAGES[0], "Info", 'https://x.org/a?b=1&c="2"')
    assert 'href="https://x.org/a?b=1&amp;c=&quot;2&quot;"' in out


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "//evil.example",
        "ftp://x.org",
        "https://",
        "https://a b.org",
        "https://x.org/a\nb",
    ],
)
def test_link_must_be_http_or_https(link):
    with pytest.raises(BannerError, match="link"):
        set_banner(PAGES[0], "x", link)


def test_uppercase_scheme_link_allowed():
    assert "HTTPS://X.ORG" in set_banner(PAGES[0], "x", "HTTPS://X.ORG")


@pytest.mark.parametrize("text", ["", "   ", "x" * 201])
def test_text_empty_or_over_200_rejected(text):
    with pytest.raises(BannerError):
        set_banner(PAGES[0], text)


def test_200_chars_is_allowed():
    set_banner(PAGES[0], "x" * 200)


def test_banner_is_inline_style_only_no_script_no_style_tag():
    out = set_banner(PAGES[0], "Hi", "https://x.org")
    block = out[out.index(START) : out.index(END) + len(END)]
    assert "<script" not in block.lower() and "<style" not in block.lower()
    assert 'style="' in block and 'role="alert"' in block and "#BF0000" in block


@pytest.mark.parametrize(
    "broken",
    [
        PAGES[0].replace("<body>", "<body>" + START),
        PAGES[0].replace("<body>", "<body>" + END),
        PAGES[0].replace("<body>", "<body>" + START + END + START + END),
    ],
)
def test_corrupt_markers_raise_never_guess(broken):
    with pytest.raises(BannerError, match="markers"):
        set_banner(broken, "x")
    with pytest.raises(BannerError, match="markers"):
        clear_banner(broken)
