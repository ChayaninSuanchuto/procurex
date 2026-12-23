from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    owner_database_url: str  # migrations and offline jobs
    readonly_database_url: str  # API, agent and MCP server
