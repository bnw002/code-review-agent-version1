from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CRA_", env_nested_delimiter="__", env_file=".env"
    )

    env: str = "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()
