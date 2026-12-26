import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from app import actions, channels, db
from app.agent import AnthropicLLM
from app.buffer import BufferClient, BufferError
from app.config import Settings
from app.users import User

# ---------------------------------------------------------------- channels


def test_routing():
    assert channels.route("video") == ["instagram", "facebook", "tiktok"]
    assert channels.route("image") == ["instagram", "facebook"]
    assert channels.route(None, text_only_ok=True) == ["facebook"]
    with pytest.raises(channels.NeedsMedia):
        channels.route(None)


def test_labels():
    assert channels.label("instagram", "video") == "Instagram (Reel)"
    assert channels.label("instagram", "image") == "Instagram"
    assert channels.label("tiktok", "video") == "TikTok"


def test_caption_counting():
    assert channels.caption_length("facebook", "a\nb") == 3
    assert channels.caption_length("instagram", "a\nb") == 4  # line break counts 2 on Instagram
    assert channels.caption_length("facebook", "\U0001f680") == 2  # emoji = 2 UTF-16 units
    assert channels.caption_problems(["instagram", "facebook"], "x" * 2200) == []
    assert "instagram allows 2200" in channels.caption_problems(["instagram"], "x" * 2201)[0]
    # 2150 chars + 30 newlines is fine for Facebook but over for Instagram
    text = ("x" * 71 + "\n") * 30 + "y" * 100
    assert channels.caption_problems(["facebook"], text) == []
    assert channels.caption_problems(["instagram"], "x" * 2190 + "\n" * 11)


# ---------------------------------------------------------------- actions


def test_transition_is_atomic(conn):
    db.ensure_user(conn, User("15550001", "Sam", "admin"))
    aid = actions.create(conn, "15550001", "social_post", {"caption": "x"})
    assert actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")
    assert not actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")  # already moved
    assert actions.transition(conn, aid, "AWAITING_APPROVAL", "EXECUTING")
    assert not actions.transition(conn, aid, "AWAITING_APPROVAL", "EXECUTING")  # double tap
    assert actions.get(conn, aid)["status"] == "EXECUTING"


def test_expire_and_cancel_all(conn):
    db.ensure_user(conn, User("15550001", "Sam", "admin"))
    a = actions.create(conn, "15550001", "social_post", {"caption": "old"}, ttl_hours=1)
    b = actions.create(conn, "15550001", "social_post", {"caption": "new"}, ttl_hours=24)
    assert actions.expire_stale(conn, db.now() + timedelta(hours=2)) == 1
    assert actions.get(conn, a)["status"] == "CANCELLED"
    assert [x["id"] for x in actions.open_actions(conn, "15550001")] == [b]
    assert actions.cancel_all(conn, "15550001") == 1
    assert actions.open_actions(conn, "15550001") == []


def test_terminal_states_cannot_be_revived(conn):
    db.ensure_user(conn, User("15550001", "Sam", "admin"))
    aid = actions.create(conn, "15550001", "social_post", {"caption": "x"})
    actions.transition(conn, aid, actions.OPEN, "CANCELLED")
    assert not actions.revise(conn, aid, {"caption": "y"})
    assert not actions.transition(conn, aid, "DRAFTING", "AWAITING_APPROVAL")


# ---------------------------------------------------------------- buffer client


def buffer_settings(**kw):
    return Settings(
        whatsapp_phone_number_id="1",
        whatsapp_access_token="t",
        whatsapp_app_secret="s",
        whatsapp_verify_token="v",
        buffer_api_key="bk",
        buffer_organization_id="org1",
        buffer_channel_instagram="ig1",
        buffer_channel_facebook="fb1",
        buffer_channel_tiktok="tt1",
        _env_file=None,
        **kw,
    )


def buffer_client(handler):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    c = BufferClient(buffer_settings(), httpx.MockTransport(handler), sleep=fake_sleep)
    c.sleeps = sleeps
    return c


def ok_post(req):
    return httpx.Response(
        200, json={"data": {"createPost": {"post": {"id": "p1", "status": "draft"}}}}
    )


def sent_input(req):
    return json.loads(req.content)["variables"]["input"]


def test_create_post_video_instagram_draft_payload():
    seen = []

    def handler(req):
        seen.append(req)
        return ok_post(req)

    c = buffer_client(handler)
    pid = asyncio.run(
        c.create_post(
            channel="instagram", text="hi #SWSA", asset_id="a1", media_kind="video", draft=True
        )
    )
    assert pid == "p1"
    req = seen[0]
    assert req.headers["authorization"] == "Bearer bk"
    assert str(req.url) == "https://api.buffer.com"
    assert sent_input(req) == {
        "text": "hi #SWSA",
        "channelId": "ig1",
        "schedulingType": "automatic",
        "mode": "addToQueue",
        "saveToDraft": True,
        "assets": [{"video": {"id": "a1"}}],
        "metadata": {"instagram": {"type": "reel", "shouldShareToFeed": True}},
    }


def test_live_post_uses_share_now_and_no_draft_flag():
    seen = []
    c = buffer_client(lambda r: (seen.append(r), ok_post(r))[1])
    asyncio.run(
        c.create_post(channel="facebook", text="t", asset_id="a", media_kind="image", draft=False)
    )
    inp = sent_input(seen[0])
    assert inp["mode"] == "shareNow" and "saveToDraft" not in inp
    assert inp["assets"] == [{"image": {"id": "a"}}] and inp["metadata"] == {
        "facebook": {"type": "post"}
    }


def test_text_only_and_tiktok_payloads():
    seen = []
    c = buffer_client(lambda r: (seen.append(r), ok_post(r))[1])
    asyncio.run(
        c.create_post(channel="facebook", text="t", asset_id=None, media_kind=None, draft=True)
    )
    asyncio.run(
        c.create_post(channel="tiktok", text="t", asset_id="a", media_kind="video", draft=True)
    )
    assert "assets" not in sent_input(seen[0])
    assert sent_input(seen[1])["channelId"] == "tt1" and "metadata" not in sent_input(seen[1])


def test_caption_is_sent_as_a_variable_not_spliced_into_the_query():
    seen = []
    c = buffer_client(lambda r: (seen.append(r), ok_post(r))[1])
    nasty = 'x" }) { id } } mutation Evil { deletePost(id: "1") { id } #'
    asyncio.run(
        c.create_post(channel="facebook", text=nasty, asset_id=None, media_kind=None, draft=True)
    )
    body = json.loads(seen[0].content)
    assert nasty not in body["query"] and body["variables"]["input"]["text"] == nasty


def test_mutation_error_and_graphql_errors_are_buffer_errors():
    c = buffer_client(
        lambda r: httpx.Response(200, json={"data": {"createPost": {"message": "Video too long"}}})
    )
    with pytest.raises(BufferError, match="Video too long"):
        asyncio.run(
            c.create_post(channel="facebook", text="t", asset_id=None, media_kind=None, draft=True)
        )
    c = buffer_client(lambda r: httpx.Response(200, json={"errors": [{"message": "bad field"}]}))
    with pytest.raises(BufferError, match="bad field"):
        asyncio.run(
            c.create_post(channel="facebook", text="t", asset_id=None, media_kind=None, draft=True)
        )


def test_missing_channel_id_fails_without_calling_buffer():
    calls = []
    s = buffer_settings()
    s.buffer_channel_tiktok = ""
    c = BufferClient(s, httpx.MockTransport(lambda r: calls.append(r) or ok_post(r)))
    with pytest.raises(BufferError, match="tiktok"):
        asyncio.run(
            c.create_post(channel="tiktok", text="t", asset_id="a", media_kind="video", draft=True)
        )
    assert calls == []


def test_5xx_is_retried_then_succeeds_and_4xx_is_not():
    attempts = []

    def flaky(req):
        attempts.append(1)
        return httpx.Response(503) if len(attempts) < 3 else ok_post(req)

    c = buffer_client(flaky)
    assert (
        asyncio.run(
            c.create_post(channel="facebook", text="t", asset_id=None, media_kind=None, draft=True)
        )
        == "p1"
    )
    assert len(attempts) == 3 and c.sleeps == [0.5, 1.0]

    attempts.clear()
    c = buffer_client(
        lambda r: (attempts.append(1), httpx.Response(400, json={"errors": [{"message": "no"}]}))[1]
    )
    with pytest.raises(BufferError):
        asyncio.run(
            c.create_post(channel="facebook", text="t", asset_id=None, media_kind=None, draft=True)
        )
    assert len(attempts) == 1


def test_gives_up_after_three_retries():
    n = []
    c = buffer_client(lambda r: (n.append(1), httpx.Response(500))[1])
    with pytest.raises(BufferError, match="not responding"):
        asyncio.run(
            c.create_post(channel="facebook", text="t", asset_id=None, media_kind=None, draft=True)
        )
    assert len(n) == 4


def test_upload_file_sends_tus_headers_and_returns_asset_id(tmp_path):
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"0123456789")
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(201, json={"id": "asset9", "status": "ready"})

    assert asyncio.run(buffer_client(handler).upload_file(f)) == "asset9"
    h = seen[0].headers
    assert str(seen[0].url) == "https://uploads.buffer.com/uploads"
    assert h["tus-resumable"] == "1.0.0" and h["upload-length"] == "10"
    assert h["content-type"] == "application/offset+octet-stream"
    import base64

    meta = dict(p.split(" ") for p in h["upload-metadata"].split(","))
    assert base64.b64decode(meta["filename"]) == b"clip.mp4"
    assert base64.b64decode(meta["organizationId"]) == b"org1"
    assert seen[0].content == b"0123456789"


def test_upload_rejection(tmp_path):
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"x")
    c = buffer_client(lambda r: httpx.Response(403, json={"error": "scope"}))
    with pytest.raises(BufferError, match="403"):
        asyncio.run(c.upload_file(f))


# ---------------------------------------------------------------- Anthropic wrapper


class FakeSDK:
    def __init__(self):
        self.calls = []
        outer = self

        class _M:
            async def create(self, **kw):
                outer.calls.append(("messages", kw))
                return "plain"

        class _B:
            messages = _M()

        async def beta_create(**kw):
            outer.calls.append(("beta", kw))
            return "beta"

        _B.messages = SimpleNamespace(create=beta_create)
        self.messages = _M()
        self.beta = _B()


def test_llm_request_shape_with_fallback():
    sdk = FakeSDK()
    s = buffer_settings(claude_effort="low")
    out = asyncio.run(AnthropicLLM(s, sdk).create(system=["s"], tools=["t"], messages=["m"]))
    kind, kw = sdk.calls[0]
    assert out == "beta" and kind == "beta"
    assert kw["model"] == "claude-sonnet-5-5"
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"] == {"effort": "low"}
    # settings the model rejects must never be sent
    assert not ({"temperature", "top_p", "top_k", "tool_choice", "thinking"} & kw.keys())


def test_llm_without_fallback_uses_plain_endpoint():
    sdk = FakeSDK()
    s = buffer_settings(claude_refusal_fallback=False)
    assert asyncio.run(AnthropicLLM(s, sdk).create(system=[], tools=[], messages=[])) == "plain"
    assert sdk.calls[0][0] == "messages" and "fallbacks" not in sdk.calls[0][1]
