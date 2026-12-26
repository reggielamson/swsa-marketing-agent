"""M4 Task 7: GitHub client (pull requests only)."""

import asyncio
import json

import httpx
import pytest

from app.github import GitHubClient, GitHubError
from tests.conftest import SITE_TOKEN


def client(site_settings, handler):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    return GitHubClient(site_settings, httpx.MockTransport(handler), sleep=fake_sleep), sleeps


def test_open_pr_sends_expected_payload(site_settings):
    seen = {}

    def handler(req: httpx.Request):
        seen.update(method=req.method, path=req.url.path, auth=req.headers["authorization"])
        seen["json"] = json.loads(req.content)
        return httpx.Response(
            201, json={"html_url": "https://github.com/owner/site/pull/3", "number": 3}
        )

    c, _ = client(site_settings, handler)
    pr = asyncio.run(c.open_pr("staging", "main", "site: x", "body text"))
    assert pr == {"html_url": "https://github.com/owner/site/pull/3", "number": 3}
    assert seen["method"] == "POST" and seen["path"] == "/repos/owner/site/pulls"
    assert seen["auth"] == f"Bearer {SITE_TOKEN}"
    assert seen["json"] == {
        "title": "site: x",
        "head": "staging",
        "base": "main",
        "body": "body text",
    }


def test_find_open_pr_uses_owner_prefixed_head(site_settings):
    seen = {}

    def handler(req: httpx.Request):
        seen["query"] = dict(req.url.params)
        return httpx.Response(200, json=[{"html_url": "https://x/pull/9", "number": 9}])

    c, _ = client(site_settings, handler)
    assert asyncio.run(c.find_open_pr("staging", "main")) == {
        "html_url": "https://x/pull/9",
        "number": 9,
    }
    assert seen["query"]["head"] == "owner:staging" and seen["query"]["base"] == "main"
    assert seen["query"]["state"] == "open"


def test_find_open_pr_returns_none_when_there_is_none(site_settings):
    c, _ = client(site_settings, lambda r: httpx.Response(200, json=[]))
    assert asyncio.run(c.find_open_pr("staging", "main")) is None


def test_retries_5xx_then_succeeds(site_settings):
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(502)
        return httpx.Response(200, json=[])

    c, sleeps = client(site_settings, handler)
    assert asyncio.run(c.find_open_pr("staging", "main")) is None
    assert len(calls) == 3 and len(sleeps) == 2


@pytest.mark.parametrize("status", [401, 403, 404, 422, 500])
def test_errors_are_user_safe_and_never_contain_the_token(site_settings, status):
    body = {"message": f"boom {SITE_TOKEN}", "errors": [{"message": SITE_TOKEN}]}
    c, _ = client(site_settings, lambda r: httpx.Response(status, json=body))
    with pytest.raises(GitHubError) as e:
        asyncio.run(c.open_pr("staging", "main", "t", "b"))
    assert SITE_TOKEN not in str(e.value) and str(e.value)


def test_no_commits_between_branches_is_explained(site_settings):
    body = {
        "message": "Validation Failed",
        "errors": [{"message": "No commits between main and staging"}],
    }
    c, _ = client(site_settings, lambda r: httpx.Response(422, json=body))
    with pytest.raises(GitHubError, match="nothing to merge"):
        asyncio.run(c.open_pr("staging", "main", "t", "b"))
