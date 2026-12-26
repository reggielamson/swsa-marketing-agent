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

    # Claude (docs/04)
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    claude_effort: str = "medium"  # low | medium | high | xhigh | max
    claude_max_tokens: int = 8000
    claude_max_iterations: int = 8
    claude_refusal_fallback: bool = True  # server-side fallbacks on a safety refusal
    history_messages: int = 20
    brand_voice_file: str = "config/brand-voice.md"

    # Buffer (docs/05)
    buffer_api_key: str = ""
    buffer_organization_id: str = ""
    buffer_channel_instagram: str = ""
    buffer_channel_facebook: str = ""
    buffer_channel_tiktok: str = ""
    # True: approved posts are saved as Buffer DRAFTS and nothing is published. Flip to false
    # only when you are ready for real posting.
    buffer_save_to_draft: bool = True

    approval_ttl_hours: int = 24

    @property
    def buffer_channels(self) -> dict[str, str]:
        return {
            "instagram": self.buffer_channel_instagram,
            "facebook": self.buffer_channel_facebook,
            "tiktok": self.buffer_channel_tiktok,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
