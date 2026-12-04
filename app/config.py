from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    whatsapp_phone_number_id: str
    whatsapp_access_token: str
    whatsapp_app_secret: str
    whatsapp_verify_token: str
    whatsapp_graph_version: str = "v21.0"
    # M1 only: comma-separated wa_ids the echo bot may reply to. Empty = reply to nobody.
    # Replaced by config/users.yaml in M2.
    echo_allowed_phones: str = ""
    log_level: str = "INFO"

    @property
    def echo_allowed(self) -> set[str]:
        return {p.strip() for p in self.echo_allowed_phones.split(",") if p.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
