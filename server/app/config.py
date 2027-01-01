from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    jarvis_api_token: SecretStr = Field(default=SecretStr("dev-jarvis-token"), min_length=1)
    jarvis_host: str = "0.0.0.0"
    jarvis_port: int = Field(default=18790, ge=1, le=65535)
    jarvis_db_path: Path = Path("./data/jarvis.db")
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4o-mini"
    scheduler_poll_seconds: float = Field(default=5, gt=0, allow_inf_nan=False)
