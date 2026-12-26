"""Buffer client: upload media, create one post per channel (docs/05). Confirmed in the M1 spike."""

import asyncio
import base64
from pathlib import Path

import httpx

from app.config import Settings

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com"
MAX_SINGLE_UPLOAD = 100 * 1024 * 1024

_CREATE_POST = """
mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id status } }
    ... on MutationError { message }
  }
}
"""


class BufferError(Exception):
    """A Buffer failure whose message is safe to show to staff."""


def _metadata(channel: str, media_kind: str | None) -> dict | None:
    video = media_kind == "video"
    if channel == "instagram":
        return {"instagram": {"type": "reel" if video else "post", "shouldShareToFeed": True}}
    if channel == "facebook":
        return {"facebook": {"type": "reel" if video else "post"}}
    return None  # TikTok: no required metadata for a video


class BufferClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep=asyncio.sleep,
    ):
        self._s = settings
        self._transport = transport
        self._sleep = sleep

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=120,
            transport=self._transport,
            headers={"Authorization": f"Bearer {self._s.buffer_api_key}"},
        )

    async def _request(self, method: str, url: str, **kw) -> httpx.Response:
        """Retry network errors, 429 and 5xx up to 3 times with backoff."""
        last: str = ""
        for attempt in range(4):
            try:
                async with self._http() as http:
                    resp = await http.request(method, url, **kw)
                if resp.status_code != 429 and resp.status_code < 500:
                    return resp
                last = f"HTTP {resp.status_code}"
            except httpx.TransportError as e:
                last = type(e).__name__
            if attempt < 3:
                await self._sleep(0.5 * 2**attempt)
        raise BufferError(f"Buffer is not responding ({last}). Try again in a few minutes.")

    async def upload_file(self, path: Path) -> str:
        """Upload one file to Buffer (single tus request). Returns the asset id."""
        data = path.read_bytes()
        if len(data) > MAX_SINGLE_UPLOAD:
            raise BufferError("That file is too large to send to Buffer.")

        def b64(s: str) -> str:
            return base64.b64encode(s.encode()).decode()

        resp = await self._request(
            "POST",
            f"{UPLOADS}/uploads",
            content=data,
            headers={
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(len(data)),
                "Upload-Metadata": (
                    f"filename {b64(path.name)},organizationId {b64(self._s.buffer_organization_id)}"
                ),
            },
        )
        if resp.status_code not in (200, 201):
            raise BufferError(f"Buffer upload failed (HTTP {resp.status_code}).")
        body = resp.json()
        if body.get("status") != "ready" or not body.get("id"):
            raise BufferError("Buffer did not accept the file.")
        return body["id"]

    async def create_post(
        self,
        *,
        channel: str,
        text: str,
        asset_id: str | None,
        media_kind: str | None,
        draft: bool,
    ) -> str:
        """Create one post (or draft) on one channel. Returns Buffer's post id."""
        channel_id = self._s.buffer_channels.get(channel, "")
        if not channel_id:
            raise BufferError(f"No Buffer channel is configured for {channel}.")
        inp: dict = {
            "text": text,
            "channelId": channel_id,
            "schedulingType": "automatic",
            "mode": "addToQueue" if draft else "shareNow",
        }
        if draft:
            inp["saveToDraft"] = True
        if asset_id and media_kind:
            inp["assets"] = [{media_kind: {"id": asset_id}}]
        meta = _metadata(channel, media_kind)
        if meta:
            inp["metadata"] = meta
        resp = await self._request(
            "POST", API, json={"query": _CREATE_POST, "variables": {"input": inp}}
        )
        try:
            body = resp.json()
        except ValueError:
            raise BufferError(
                f"Unexpected response from Buffer (HTTP {resp.status_code})."
            ) from None
        if body.get("errors"):
            msg = str(body["errors"][0].get("message", "unknown error"))
            raise BufferError(f"Buffer rejected the request: {msg[:200]}")
        result = (body.get("data") or {}).get("createPost") or {}
        if "message" in result:
            raise BufferError(str(result["message"])[:200])
        post = result.get("post") or {}
        if not post.get("id"):
            raise BufferError("Buffer did not return a post id.")
        return post["id"]
