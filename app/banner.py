"""Site-wide notice banner: exact insert and exact removal (docs/06, M4 design).

The block is wrapped in marker comments and inserted right after the opening <body> tag, as
"\\n" + START + block + END. `clear_banner` removes exactly that span, so set-then-clear returns
the original page byte for byte. Text is HTML-escaped; the banner uses inline style only (the site
has no JavaScript and no shared stylesheet).
"""

import html
import re
from urllib.parse import urlparse

START = "<!-- swsa-banner:start -->"
END = "<!-- swsa-banner:end -->"
MAX_TEXT = 200

_BODY = re.compile(r"(?is)<body\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>")
_BANNER = re.compile(r"\n?" + re.escape(START) + r".*?" + re.escape(END), re.DOTALL)

_BOX = (
    "background:#BF0000;color:#fff;font-family:Arial,sans-serif;font-size:14px;"
    "line-height:1.4;padding:12px 56px;text-align:center"
)
_LINK = "color:#fff;text-decoration:underline;margin-left:8px"


class BannerError(Exception):
    """Safe to show to the user."""


def has_banner(page: str) -> bool:
    return START in page and END in page


def _check_markers(page: str) -> None:
    if (page.count(START), page.count(END)) not in {(0, 0), (1, 1)} or (
        has_banner(page) and page.index(START) > page.index(END)
    ):
        raise BannerError(
            "This page has damaged banner markers, so I stopped. An admin needs to fix it."
        )


def _clean_link(link: str | None) -> str | None:
    if link is None or not link.strip():
        return None
    link = link.strip()
    parsed = urlparse(link)
    if (
        parsed.scheme.lower() not in ("http", "https")
        or not parsed.netloc
        or re.search(r"\s", link)
    ):
        raise BannerError("The banner link must be a full http or https address with no spaces.")
    return link


def set_banner(page: str, text: str, link: str | None = None) -> str:
    _check_markers(page)
    text = " ".join((text or "").split())
    if not text:
        raise BannerError("The banner needs some text.")
    if len(text) > MAX_TEXT:
        raise BannerError(f"The banner text is {len(text)} characters; the limit is {MAX_TEXT}.")
    link = _clean_link(link)
    page = clear_banner(page)
    m = _BODY.search(page)
    if not m:
        raise BannerError("I couldn't find the page's body tag to put the banner under.")
    inner = html.escape(text, quote=True)
    if link:
        inner += f'<a href="{html.escape(link, quote=True)}" style="{_LINK}">More info</a>'
    block = f'<div role="alert" style="{_BOX}">{inner}</div>'
    return page[: m.end()] + "\n" + START + block + END + page[m.end() :]


def clear_banner(page: str) -> str:
    _check_markers(page)
    return _BANNER.sub("", page, count=1)
