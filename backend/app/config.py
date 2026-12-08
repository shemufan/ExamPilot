from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: PostgresDsn = PostgresDsn(
        "postgresql+psycopg://exampilot:local_dev_only@127.0.0.1:5432/exampilot"
    )
    database_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)
    delete_preview_signing_key: SecretStr = SecretStr("")
    private_storage_path: Path = ROOT / "runtime" / "uploads"
    embedding_model_id: str = "intfloat/multilingual-e5-small"
    embedding_model_path: Path = ROOT / "runtime" / "models" / "multilingual-e5-small"
    embedding_local_files_only: bool = True
    ai_max_concurrency: int = Field(default=3, ge=3, le=3)
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_input_micros_per_million: int | None = Field(default=None, ge=0)
    llm_output_micros_per_million: int | None = Field(default=None, ge=0)

    @field_validator("embedding_local_files_only")
    @classmethod
    def require_local_model(cls, value: bool) -> bool:
        if not value:
            raise ValueError("工程初始化只允许使用本地模型文件。")
        return value
