"""Runtime configuration, read from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
DEV_SECRET = "dev-only-secret-change-me-in-production"


def _bundled(copied: str, original: Path) -> Path:
    """Vercel ships only the backend folder, so its build copies the dataset and web app in (see vercel.json)."""
    return BACKEND / copied if (BACKEND / copied).is_dir() else original


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"
    vercel: str = ""  # Vercel sets VERCEL=1 itself
    database_url: str = f"sqlite:///{(REPO_ROOT / 'twiggy.db').as_posix()}"
    data_dir: Path = _bundled("bundled_data", REPO_ROOT / "data")
    static_dir: Path = _bundled("bundled_web", REPO_ROOT / "frontend" / "dist")

    jwt_secret: SecretStr = SecretStr(DEV_SECRET)
    session_hours: int = 24 * 7
    mcp_token_days: int = 30

    # Ordering rules
    second_confirmation_above: int = 2000
    confirmation_ttl_seconds: int = 600

    # Order simulator: seconds after placement at which each stage begins
    sim_accepted_after: int = 10
    sim_preparing_after: int = 60
    sim_out_for_delivery_after: int = 90
    sim_delivered_after: int = 120

    # Genie: any OpenAI-compatible chat-completions endpoint
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_input_usd_per_million: float = 0.0
    llm_output_usd_per_million: float = 0.0

    @property
    def is_production(self) -> bool:
        return self.environment == "production" or bool(self.vercel)

    @property
    def sqlalchemy_url(self) -> str:
        """Hosts hand out postgres:// URLs; SQLAlchemy needs the driver named."""
        for prefix in ("postgres://", "postgresql://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url.removeprefix(prefix)
        return self.database_url

    @model_validator(mode="after")
    def _require_real_secret(self) -> "Settings":
        if self.is_production and self.jwt_secret.get_secret_value() == DEV_SECRET:
            raise ValueError("JWT_SECRET must be set in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
