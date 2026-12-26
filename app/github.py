"""GitHub client: find and open the staging -> main pull request (docs/06).

Only pull requests. Nothing here can merge, push or touch branches, and the token never appears in
an error message (responses are not echoed; only fixed, user-safe text is raised).
"""

import asyncio

import httpx

from app.config import Settings

API = "https://api.github.com"


class GitHubError(Exception):
    """User-safe message; never contains the token or response bodies."""


class GitHubClient:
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
            base_url=API,
            timeout=30,
            transport=self._transport,
            headers={
                "Authorization": f"Bearer {self._s.github_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "swsa-marketing-agent",
            },
        )

    async def _request(self, method: str, path: str, **kw) -> httpx.Response:
        """Retry network errors, 429 and 5xx up to 3 attempts with backoff."""
        last = ""
        for attempt in range(3):
            try:
                async with self._http() as http:
                    resp = await http.request(method, path, **kw)
                if resp.status_code != 429 and resp.status_code < 500:
                    return resp
                last = f"HTTP {resp.status_code}"
            except httpx.TransportError as e:
                last = type(e).__name__
            if attempt < 2:
                await self._sleep(0.5 * 2**attempt)
        raise GitHubError(f"GitHub is not responding ({last}). Try again in a few minutes.")

    @staticmethod
    def _fail(resp: httpx.Response) -> GitHubError:
        code = resp.status_code
        if code in (401, 403):
            return GitHubError(
                "GitHub didn't accept the access token (it may have expired). An admin needs to "
                "renew it."
            )
        if code == 404:
            return GitHubError(
                "GitHub can't find the website repository, or the token can't see it."
            )
        if code == 422:
            text = resp.text.lower()
            if "no commits between" in text:
                return GitHubError(
                    "There's nothing to merge: staging has no changes compared with main."
                )
            return GitHubError("GitHub rejected the pull request.")
        return GitHubError(f"GitHub returned an error ({code}).")

    async def find_open_pr(self, head: str, base: str) -> dict | None:
        repo = self._s.github_repo
        owner = repo.split("/")[0]
        resp = await self._request(
            "GET",
            f"/repos/{repo}/pulls",
            params={"state": "open", "head": f"{owner}:{head}", "base": base},
        )
        if resp.status_code != 200:
            raise self._fail(resp)
        items = resp.json()
        if not items:
            return None
        return {"html_url": items[0]["html_url"], "number": items[0]["number"]}

    async def open_pr(self, head: str, base: str, title: str, body: str) -> dict:
        resp = await self._request(
            "POST",
            f"/repos/{self._s.github_repo}/pulls",
            json={"title": title, "head": head, "base": base, "body": body},
        )
        if resp.status_code != 201:
            raise self._fail(resp)
        data = resp.json()
        return {"html_url": data["html_url"], "number": data["number"]}
