import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DISPLAY_TZ: str = "Asia/Kolkata"
    SUBMISSION_DATE_BASIS: str = "last_push"
    GITHUB_README_LOOKUP: bool = False
    MAX_UPLOAD_MB: int = 2
    MAX_STUDENTS: int = 500
    ROSTER_TTL_HOURS: int = 12
    MAX_ROSTERS: int = 50
    JOB_TTL_HOURS: int = 2
    DOCKER_CONCURRENCY: int = 3
    DOCKER_HUB_RATE_LIMIT_SEMAPHORE: int = 5
    CONTAINER_TIMEOUT_SECONDS: int = 45

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()
