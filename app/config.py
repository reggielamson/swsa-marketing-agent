from functools import lru_cache

from pydantic import model_validator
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

    # Cost and abuse caps (docs/10, 14). The Anthropic console spend limit stays the hard backstop.
    daily_message_cap: int = 100  # model-bound messages per user per rolling 24 h
    daily_cost_cap_usd: float = 2.0  # estimated, all users, rolling 24 h
    monthly_cost_cap_usd: float = 15.0  # estimated, all users, calendar month (UTC)
    # Estimated prices in USD per million tokens, used only for the caps above.
    price_input_per_mtok: float = 2.0
    price_output_per_mtok: float = 10.0
    price_cache_read_per_mtok: float = 0.10
    price_cache_write_per_mtok: float = 2.50
    backup_dir: str = "/data/backups"
    backup_keep_days: int = 14

    # Website flow (docs/06)
    github_repo: str = ""  # owner/name of the site repo
    github_token: str = ""  # fine-grained PAT limited to that repo
    github_staging_branch: str = "staging"
    github_main_branch: str = "main"
    github_committer_name: str = "SWSA Marketing Agent"
    github_committer_email: str = "swsa-agent@users.noreply.github.com"
    site_clone_dir: str = "/data/site"
    site_remote_url: str = ""  # tests only; empty means https://github.com/<github_repo>.git
    staging_url: str = ""
    site_editable_paths: str = "*.html,styles.css,press/**,jnc27/**,images/**"
    site_banner_pages: str = (
        "index.html,about.html,brew-ski-fest.html,golf-tournament.html,jumpfest.html,privacy.html"
    )
    site_image_max_width: int = 1600
    # Read-only reference files the agent may read for design guidance (not editable).
    site_reference_files: str = "CLAUDE.md,site-profile.md"

    @property
    def editable_globs(self) -> list[str]:
        return [g.strip() for g in self.site_editable_paths.split(",") if g.strip()]

    @property
    def reference_files(self) -> list[str]:
        return [p.strip() for p in self.site_reference_files.split(",") if p.strip()]

    @property
    def banner_pages(self) -> list[str]:
        return [p.strip() for p in self.site_banner_pages.split(",") if p.strip()]

    @model_validator(mode="after")
    def _staging_is_not_main(self):
        # The agent pushes to the staging branch only; never let that name be the main branch.
        if self.github_staging_branch.strip().lower() == self.github_main_branch.strip().lower():
            raise ValueError("GITHUB_STAGING_BRANCH and GITHUB_MAIN_BRANCH must differ")
        return self

    @property
    def site_enabled(self) -> bool:
        return bool(self.github_repo and self.github_token)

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
