from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = Field(default="", repr=False)
    GOOGLE_REDIRECT_URI: str = "http://127.0.0.1:0"
    CLASSROOM_PROFILE: str = Field(default="default", pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    CLASSROOM_EMAIL: str = ""
    CLASSROOM_READ_ONLY: bool = False
    CLASSROOM_UPLOAD_DIR: str = ""
    CLASSROOM_MAX_FILE_MB: int = Field(default=25, ge=1, le=100)
    LLM_API_KEY: str = Field(default="", repr=False)
    LLM_BASE_URL: str = ""
    LLM_MODEL_ID: str = ""


class ClassroomError(Exception):
    """Only messages safe for MCP clients belong here."""


settings = Settings()
