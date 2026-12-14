from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    ollama_host: str = Field(
        default="http://10.22.28.190:11434",
        alias="OLLAMA_HOST",
    )
    llm_model: str = Field(default="gemma4:26b", alias="LLM_MODEL")
    vlm_model: str = Field(default="qwen3-vl:8b-instruct", alias="VLM_MODEL")
    embedding_model: str = Field(
        default="embeddinggemma:latest",
        alias="EMBEDDING_MODEL",
    )
    ollama_timeout_seconds: float = Field(default=120.0, alias="OLLAMA_TIMEOUT_SECONDS")
    gradio_host: str = Field(default="0.0.0.0", alias="GRADIO_HOST")
    gradio_port: int = Field(default=7860, alias="GRADIO_PORT")
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    db_host: str = Field(default="localhost", alias="DB_HOST")
    db_port: int = Field(default=15432, alias="DB_PORT")
    db_name: str = Field(default="app_db", alias="DB_NAME")
    db_user: str = Field(default="app_user", alias="DB_USER")
    db_password: str = Field(default="app_secret", alias="DB_PASSWORD")
    secret_key: str = Field(default="", alias="SECRET_KEY")
    vector_db_path: str = Field(
        default="/app/data/vector_store", alias="VECTOR_DB_PATH"
    )
    output_dir: str = Field(default="data/outputs", alias="OUTPUT_DIR")
    recipe_count: int = Field(default=2, ge=1, le=5, alias="RECIPE_COUNT")


@lru_cache
def get_settings() -> Settings:
    """Return one immutable application configuration instance."""
    return Settings()


settings = get_settings()
