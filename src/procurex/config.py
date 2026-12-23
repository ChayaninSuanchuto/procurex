from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    owner_database_url: str = ""  # migrations and offline jobs only
    readonly_database_url: str  # API, agent and MCP server

    llm_provider: Literal["ollama", "claude"] = "ollama"
    ollama_model: str = "qwen3.5:9b-q4_K_M"
    ollama_host: str | None = None  # default: the local server
    claude_model: str = "claude-opus-5-6"
    anthropic_api_key: str | None = None
