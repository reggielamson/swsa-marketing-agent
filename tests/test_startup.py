import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import get_settings
from app.users import UsersFileError


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k, v in {
        "WHATSAPP_PHONE_NUMBER_ID": "1",
        "WHATSAPP_ACCESS_TOKEN": "t",
        "WHATSAPP_APP_SECRET": "s",
        "WHATSAPP_VERIFY_TOKEN": "v",
        "DATABASE_PATH": str(tmp_path / "db" / "agent.db"),
        "MEDIA_DIR": str(tmp_path / "media"),
        "USERS_FILE": str(tmp_path / "users.yaml"),
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.chdir(tmp_path)  # so a developer's real .env is not read
    get_settings.cache_clear()
    main._load_users.cache_clear()
    yield tmp_path
    get_settings.cache_clear()
    main._load_users.cache_clear()


def test_startup_creates_db_and_media_dir(env):
    (env / "users.yaml").write_text("users:\n  - {phone: '15550001', name: Sam, role: admin}\n")
    with TestClient(main.app) as c:
        assert c.get("/healthz").json() == {"ok": True}
    assert (env / "db" / "agent.db").exists() and (env / "media").is_dir()


def test_startup_fails_fast_without_users_file(env):
    with pytest.raises(UsersFileError), TestClient(main.app):
        pass
