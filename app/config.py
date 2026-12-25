from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    whatsapp_phone_number_id: str
    whatsapp_access_token: str
    whatsapp_app_secret: str
    whatsapp_verify_token: str
    whatsapp_graph_version: str = "v21.0"

    public_base_url: str = ""
    media_dir: str = "/data/media"
    database_path: str = "/data/agent.db"
    users_file: str = "config/users.yaml"
    media_retention_days: int = 30
    media_max_bytes: int = 64 * 1024 * 1024
    message_retention_days: int = 90
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
