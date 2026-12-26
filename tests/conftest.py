import hashlib
import hmac
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import db, gateway, main
from app.agent import Agent
from app.buffer import BufferError
from app.config import Settings, get_settings
from app.handler import make_handler
from app.site_git import SiteRepo
from app.users import User
from app.whatsapp import MediaTooLarge

SECRET = "s3cret"
ADMIN = User("15550001", "Sam", "admin")
EDITOR = User("15550002", "Alex", "editor")

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


class FakeWhatsApp:
    """Records outbound calls; serves canned media. Same interface as WhatsAppClient."""

    def __init__(self):
        self.sent: list[tuple] = []
        self.media: dict[str, tuple[dict, bytes]] = {}  # media_id -> (info, bytes)
        self.fail_sends = False

    async def send_text(self, to, text):
        if self.fail_sends:
            raise RuntimeError("boom")
        self.sent.append(("text", to, text))
        return ["wamid.out"]

    async def send_buttons(self, to, body, buttons):
        self.sent.append(("buttons", to, body, buttons))

    async def send_media(self, to, kind, link, caption=None):
        self.sent.append((kind, to, link, caption))

    async def get_media_info(self, media_id):
        return {**self.media[media_id][0], "url": f"https://lookaside.example/{media_id}"}

    async def download(self, url, dest: Path, max_bytes):
        data = self.media[url.rsplit("/", 1)[1]][1]
        if len(data) > max_bytes:
            raise MediaTooLarge("too big")
        dest.write_bytes(data)
        return len(data)

    def add_media(self, media_id, mime, data, **info):
        self.media[media_id] = ({"mime_type": mime, "file_size": len(data), **info}, data)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        whatsapp_phone_number_id="1",
        whatsapp_access_token="t",
        whatsapp_app_secret=SECRET,
        whatsapp_verify_token="vt",
        public_base_url="https://agent.test",
        media_dir=str(tmp_path / "media"),
        database_path=str(tmp_path / "agent.db"),
        _env_file=None,
    )


@pytest.fixture
def wa():
    return FakeWhatsApp()


@pytest.fixture
def conn(settings):
    db.init(settings.database_path)
    c = db.connect(settings.database_path)
    yield c
    c.close()


@pytest.fixture
def users():
    return {ADMIN.phone: ADMIN, EDITOR.phone: EDITOR}


@pytest.fixture
def client(settings, wa, users, conn):
    main.app.dependency_overrides[get_settings] = lambda: settings
    main.app.dependency_overrides[main.get_users] = lambda: users
    main.app.dependency_overrides[main.get_wa] = lambda: wa
    # Never build the real agent in tests (a developer's .env may hold real keys).
    main.app.dependency_overrides[main.get_handler] = lambda: gateway.stub_handler
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def text_msg(msg_id="wamid.1", sender=ADMIN.phone, body="hi"):
    return {"id": msg_id, "from": sender, "type": "text", "text": {"body": body}}


def media_msg(kind, media_id, msg_id="wamid.m1", sender=ADMIN.phone, caption=None):
    m = {"id": media_id}
    if caption:
        m["caption"] = caption
    return {"id": msg_id, "from": sender, "type": kind, kind: m}


def button_msg(button_id, msg_id="wamid.b1", sender=ADMIN.phone):
    return {
        "id": msg_id,
        "from": sender,
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": button_id, "title": "OK"}},
    }


def webhook_body(*messages, statuses=()):
    return json.dumps(
        {
            "entry": [
                {"changes": [{"value": {"messages": list(messages), "statuses": list(statuses)}}]}
            ]
        }
    ).encode()


def signed_post(client, body: bytes, sign=True):
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": sig if sign else "sha256=bad"}
    )


# ---------------------------------------------------------------- M3 fakes


class FakeBuffer:
    """Stands in for BufferClient. Records every call; can fail chosen channels."""

    def __init__(self):
        self.uploads: list[str] = []
        self.posts: list[dict] = []
        self.fail_channels: set[str] = set()
        self.fail_upload = False

    async def upload_file(self, path):
        if self.fail_upload:
            raise BufferError("upload exploded")
        self.uploads.append(Path(path).name)
        return "asset-1"

    async def create_post(self, *, channel, text, asset_id, media_kind, draft):
        if channel in self.fail_channels:
            raise BufferError(f"{channel} rejected the post")
        self.posts.append(
            {
                "channel": channel,
                "text": text,
                "asset_id": asset_id,
                "kind": media_kind,
                "draft": draft,
            }
        )
        return f"post-{channel}"


def tool_use(name, input_, id_="tu_1"):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def llm_response(*blocks, stop_reason=None):
    if stop_reason is None:
        stop_reason = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return SimpleNamespace(stop_reason=stop_reason, content=list(blocks), usage=None)


class ScriptedLLM:
    """Returns canned responses in order and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.exhausted = False

    async def create(self, *, system, tools, messages):
        self.calls.append(
            {"system": system, "tools": tools, "messages": [dict(m) for m in messages]}
        )
        if not self.responses:
            self.exhausted = True  # the handler swallows errors, so the fixture checks this flag
            raise AssertionError("ScriptedLLM ran out of responses")
        return self.responses.pop(0)


@pytest.fixture
def buffer():
    return FakeBuffer()


@pytest.fixture
def agent_env(settings, wa, users, conn, buffer):
    """A real Agent+handler wired to fakes. Set env.llm.responses before sending messages."""
    settings.buffer_save_to_draft = True
    llm = ScriptedLLM()
    agent = Agent(settings, llm, brand_voice="Be warm. Always use #SWSA.")
    env = SimpleNamespace(llm=llm, agent=agent, handler=make_handler(agent, buffer))
    main.app.dependency_overrides[get_settings] = lambda: settings
    main.app.dependency_overrides[main.get_users] = lambda: users
    main.app.dependency_overrides[main.get_wa] = lambda: wa
    main.app.dependency_overrides[main.get_handler] = lambda: env.handler
    env.client = TestClient(main.app)
    yield env
    main.app.dependency_overrides.clear()
    assert not llm.exhausted, "the agent called the model more times than the test scripted"


# ---------------------------------------------------------------- M4 site fixtures

PAGE = (
    "<!DOCTYPE html>\n<html>\n<head><title>{t}</title></head>\n<body>\n"
    "<nav><a href='index.html'>Home</a></nav>\n<h1>{t}</h1>\n<p>Phone: 555-0000</p>\n"
    "<footer>SWSA</footer>\n</body>\n</html>\n"
)
SITE_TOKEN = "ghp_FAKETOKENabcdefghijklmnopqrstuvwx1234"


def git(cwd, *args, check=True):
    r = subprocess.run(
        check=False,
        args=[
            "git",
            "-c",
            "user.name=T",
            "-c",
            "user.email=t@example.com",
            "-c",
            "core.autocrlf=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if check and r.returncode:
        raise RuntimeError(f"git {args} failed: {r.stderr}")
    return r.stdout.strip()


class SiteOrigin:
    """A throwaway bare 'origin' with main and staging, seeded like the live site."""

    def __init__(self, root: Path):
        self.root = root
        self.url = str(root / "origin.git")
        git(root, "init", "-q", "--bare", "-b", "main", self.url)
        self.work = root / "seed"
        git(root, "clone", "-q", self.url, str(self.work))
        git(self.work, "checkout", "-q", "-b", "main")
        for name in ("index.html", "about.html"):
            (self.work / name).write_text(PAGE.format(t=name))
        (self.work / "styles.css").write_text("body{margin:0}\n")
        (self.work / "notes.md").write_text("internal notes\n")
        (self.work / "marketing-assets").mkdir()
        (self.work / "marketing-assets" / "x.html").write_text(PAGE.format(t="x"))
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "seed")
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "checkout", "-q", "-b", "staging")
        git(self.work, "push", "-q", "origin", "staging")

    def push(self, branch: str, path: str, content: str) -> str:
        """Simulate someone else pushing a change to origin/<branch>."""
        other = self.root / f"other-{abs(hash((branch, path, content)))}"
        git(self.root, "clone", "-q", self.url, str(other))
        git(other, "checkout", "-q", branch)
        target = other / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", f"other: {path}")
        git(other, "push", "-q", "origin", branch)
        return git(other, "rev-parse", "HEAD")

    def push_bytes(self, branch: str, path: str, data: bytes) -> str:
        other = self.root / f"otherb-{abs(hash((branch, path, data)))}"
        git(self.root, "clone", "-q", self.url, str(other))
        git(other, "checkout", "-q", branch)
        target = other / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", f"other bytes: {path}")
        git(other, "push", "-q", "origin", branch)
        return git(other, "rev-parse", "HEAD")

    def push_symlink(self, branch: str, path: str, target: str) -> str:
        import os

        other = self.root / f"otherl-{abs(hash((branch, path, target)))}"
        git(self.root, "clone", "-q", self.url, str(other))
        git(other, "checkout", "-q", branch)
        link = other / path
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_dir() and not link.is_symlink():
            shutil.rmtree(link)
        elif link.exists() or link.is_symlink():
            link.unlink()
        os.symlink(target, link)
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", f"link: {path}")
        git(other, "push", "-q", "origin", branch)
        return git(other, "rev-parse", "HEAD")

    def raw(self, branch: str, path: str) -> bytes:
        """Exact bytes of a file on origin (no newline translation)."""
        return subprocess.run(
            ["git", "--git-dir", self.url, "show", f"{branch}:{path}"],
            capture_output=True,
            check=True,
        ).stdout

    def head(self, branch: str) -> str:
        return git(self.root, "--git-dir", self.url, "rev-parse", branch)

    def show(self, branch: str, path: str) -> str:
        return git(self.root, "--git-dir", self.url, "show", f"{branch}:{path}")


@pytest.fixture
def site_origin(tmp_path):
    return SiteOrigin(tmp_path)


@pytest.fixture
def site_settings(settings, site_origin, tmp_path):
    settings.github_repo = "owner/site"
    settings.github_token = SITE_TOKEN
    settings.site_remote_url = site_origin.url
    settings.site_clone_dir = str(tmp_path / "clone")
    settings.staging_url = "https://staging.example.org"
    return settings


@pytest.fixture
def site_env(site_settings, wa, users, conn, buffer, github):
    """Like agent_env, but the agent also has a SiteRepo (real git, local bare origin)."""
    site_settings.buffer_save_to_draft = True
    llm = ScriptedLLM()
    repo = SiteRepo(site_settings)
    agent = Agent(site_settings, llm, brand_voice="Be warm.", site=repo)
    env = SimpleNamespace(
        llm=llm,
        agent=agent,
        repo=repo,
        github=github,
        handler=make_handler(agent, buffer, site=repo, github=github),
    )
    main.app.dependency_overrides[get_settings] = lambda: site_settings
    main.app.dependency_overrides[main.get_users] = lambda: users
    main.app.dependency_overrides[main.get_wa] = lambda: wa
    main.app.dependency_overrides[main.get_handler] = lambda: env.handler
    env.client = TestClient(main.app)
    yield env
    main.app.dependency_overrides.clear()
    assert not llm.exhausted, "the agent called the model more times than the test scripted"


class FakeGitHub:
    """Stands in for GitHubClient: records PR calls; can report an existing PR or fail."""

    def __init__(self):
        self.opened: list[dict] = []
        self.existing: dict | None = None
        self.fail = False

    async def find_open_pr(self, head, base):
        return self.existing

    async def open_pr(self, head, base, title, body):
        from app.github import GitHubError

        if self.fail:
            raise GitHubError("GitHub rejected the pull request")
        self.opened.append({"head": head, "base": base, "title": title, "body": body})
        return {"html_url": "https://github.com/owner/site/pull/7", "number": 7}


@pytest.fixture
def github():
    return FakeGitHub()
