"""WhatsApp Cloud API client (official API only). See docs/02."""

import asyncio
import hashlib
import hmac
import re
from pathlib import Path

import httpx

from app.config import Settings

MAX_TEXT = 4096
MAX_CAPTION = 1024
MAX_BUTTONS = 3
MAX_BUTTON_TITLE = 20
_MEDIA_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class WhatsAppError(Exception):
    pass


class MediaTooLarge(WhatsAppError):
    pass


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Check X-Hub-Signature-256 (HMAC-SHA256 of the raw body)."""
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def split_text(text: str, limit: int = MAX_TEXT) -> list[str]:
    """Split text into chunks of at most `limit` chars, preferring paragraph/line/word breaks."""
    text = text.strip()
    chunks: list[str] = []
    while len(text) > limit:
        cut = -1
        for sep in ("\n\n", "\n", " "):
            cut = text.rfind(sep, 0, limit)
            if cut >= limit // 2:
                break
            cut = -1
        if cut < 0:
            cut = limit
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks


class WhatsAppClient:
    """Thin async wrapper over the Graph API. `transport` is for tests (httpx.MockTransport)."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep=asyncio.sleep,
    ):
        self._s = settings
        self._transport = transport
        self._sleep = sleep

    async def _request(self, method: str, url: str, **kw) -> httpx.Response:
        """Retry connection failures, 429 and 502/503/504 up to 3 attempts with backoff.

        Read timeouts are not retried (the message may already have been accepted).
        """
        for attempt in range(3):
            try:
                async with self._http() as http:
                    resp = await http.request(method, url, **kw)
                if resp.status_code not in (429, 502, 503, 504) or attempt == 2:
                    return resp
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if attempt == 2:
                    raise
            await self._sleep(0.5 * 2**attempt)
        raise AssertionError("unreachable")

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=30,
            transport=self._transport,
            headers={"Authorization": f"Bearer {self._s.whatsapp_access_token}"},
        )

    def _graph(self, path: str) -> str:
        return f"https://graph.facebook.com/{self._s.whatsapp_graph_version}/{path}"

    async def _send(self, payload: dict) -> str | None:
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", **payload}
        resp = await self._request(
            "POST", self._graph(f"{self._s.whatsapp_phone_number_id}/messages"), json=body
        )
        if resp.status_code >= 400:
            # Do not include the request body or token in the error.
            raise WhatsAppError(f"send failed: HTTP {resp.status_code} {resp.text[:300]}")
        msgs = resp.json().get("messages") or [{}]
        return msgs[0].get("id")

    async def send_text(self, to: str, text: str) -> list[str | None]:
        return [
            await self._send({"to": to, "type": "text", "text": {"body": chunk}})
            for chunk in split_text(text)
        ]

    async def send_buttons(self, to: str, body: str, buttons: list[tuple[str, str]]) -> str | None:
        """Interactive reply buttons: (id, title) pairs, max 3, title max 20 chars."""
        if not 1 <= len(buttons) <= MAX_BUTTONS:
            raise ValueError(f"need 1-{MAX_BUTTONS} buttons")
        if any(len(title) > MAX_BUTTON_TITLE for _, title in buttons):
            raise ValueError(f"button title over {MAX_BUTTON_TITLE} chars")
        return await self._send(
            {
                "to": to,
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": body[:MAX_CAPTION]},
                    "action": {
                        "buttons": [
                            {"type": "reply", "reply": {"id": bid, "title": title}}
                            for bid, title in buttons
                        ]
                    },
                },
            }
        )

    async def send_media(
        self, to: str, kind: str, link: str, caption: str | None = None
    ) -> str | None:
        """Send an image or video by public HTTPS link."""
        if kind not in ("image", "video"):
            raise ValueError("kind must be image or video")
        media: dict = {"link": link}
        if caption:
            media["caption"] = caption[:MAX_CAPTION]
        return await self._send({"to": to, "type": kind, kind: media})

    async def get_media_info(self, media_id: str) -> dict:
        """GET /{media_id} -> {url, mime_type, file_size, ...} (the url is short-lived)."""
        if not _MEDIA_ID.fullmatch(media_id):
            raise WhatsAppError("invalid media id")
        resp = await self._request("GET", self._graph(media_id))
        if resp.status_code >= 400:
            raise WhatsAppError(f"media lookup failed: HTTP {resp.status_code}")
        return resp.json()

    async def download(self, url: str, dest: Path, max_bytes: int) -> int:
        """Stream a media url (needs the bearer token) to `dest`; abort past `max_bytes`."""
        if not url.startswith("https://"):
            raise WhatsAppError("media url is not https")
        total = 0
        try:
            async with self._http() as http, http.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    raise WhatsAppError(f"media download failed: HTTP {resp.status_code}")
                with dest.open("wb") as f:
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise MediaTooLarge(f"over {max_bytes} bytes")
                        f.write(chunk)
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return total
