"""Application Configuration using Pydantic Settings."""

import os
from datetime import date
from typing import List, Optional, Union
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """UniDrop Backend Application Settings."""

    APP_NAME: str = "UniDrop API"
    APP_ENV: str = "development"
    APP_VERSION: str = "1.1.0"
    DEBUG: bool = True

    API_PREFIX: str = "/api"
    API_V1_STR: str = "/api/v1"

    # Supabase Configuration
    SUPABASE_URL: str = "https://your-project.supabase.co"
    SUPABASE_PUBLISHABLE_KEY: Optional[str] = None
    SUPABASE_ANON_KEY: Optional[str] = None
    SUPABASE_SECRET_KEY: Optional[str] = None
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = None
    SUPABASE_JWT_SECRET: Optional[str] = None

    # Explicit authentication mode: "live" | "mock" | "auto"
    AUTH_MODE: str = "live"

    # Security & Keyed OTP Hashing
    OTP_PEPPER: str = ""
    OTP_EXPIRY_MINUTES: int = Field(default=10, ge=1, le=60)
    OTP_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=10)
    OTP_COOLDOWN_SECONDS: int = Field(default=300, ge=60, le=3600)
    STUDENT_CREDENTIAL_REGEN_SECONDS: int = Field(default=60, ge=60, le=3600)
    PICKUP_DISPATCH_ENABLED: bool = False
    PICKUP_DISPATCH_INTERVAL_SECONDS: int = Field(default=30, ge=1, le=3600)
    PICKUP_DISPATCH_RETRY_SECONDS: int = Field(default=60, ge=1, le=3600)
    PICKUP_DISPATCH_MAX_ATTEMPTS: int = Field(default=3, ge=1, le=10)

    # Local-only JWT secret for mock tokens. MUST differ from SUPABASE_JWT_SECRET.
    LOCAL_JWT_SECRET: str = ""

    HOSTEL_BATCH_CAPACITY: int = Field(default=10, ge=1, le=100)

    # Lecture-aware notification scheduling. Holiday dates are campus-local.
    NOTIFICATION_MIN_FREE_MINUTES: int = Field(default=15, ge=1, le=120)
    NOTIFICATION_MISSING_TIMETABLE_DELAY_MINUTES: int = Field(default=30, ge=0, le=1440)
    CAMPUS_HOLIDAYS: list[date] = Field(default_factory=list)

    # OCR Configuration (Phase 3A)
    TESSERACT_CMD: str = ""
    OCR_LANGUAGE: str = "eng"
    OCR_ENABLED: bool = True
    OCR_SHARED_CONCURRENCY: int = Field(default=0, ge=0, le=4)
    OCR_MAX_FILE_SIZE_MB: int = Field(default=10, ge=1, le=50)
    OCR_TIMEOUT_SECONDS: int = Field(default=30, ge=1, le=120)
    OCR_MAX_IMAGE_PIXELS: int = Field(default=4000000, ge=1, le=20000000)  # ~2000x2000

    # CORS origins can be provided as a comma-separated string or a list
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    @property
    def publishable_key(self) -> str:
        return (self.SUPABASE_PUBLISHABLE_KEY or self.SUPABASE_ANON_KEY or "").strip()

    @property
    def secret_key(self) -> str:
        return (self.SUPABASE_SECRET_KEY or self.SUPABASE_SERVICE_ROLE_KEY or "").strip()

    @property
    def is_live_configured(self) -> bool:
        """True only when live Supabase credentials are present and valid."""
        url = self.SUPABASE_URL.lower().strip()
        if not url or "your-project.supabase.co" in url or "example.com" in url:
            return False
        has_valid_pub = bool(self.publishable_key) and "your-supabase" not in self.publishable_key.lower()
        has_valid_sec = bool(self.secret_key) and "your-supabase" not in self.secret_key.lower()
        return has_valid_pub and has_valid_sec and url.startswith("https://") and url.rstrip("/").endswith(".supabase.co")

    @property
    def auth_mode_effective(self) -> str:
        return self.AUTH_MODE

    @property
    def mock_auth_enabled(self) -> bool:
        return self.AUTH_MODE == "mock" and self.APP_ENV == "development"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    @model_validator(mode="after")
    def validate_security(self):
        """Fail closed when live configuration is incomplete or insecure defaults are used."""
        if self.AUTH_MODE not in ("live", "mock"):
            raise ValueError("AUTH_MODE must be live or mock.")
        if self.AUTH_MODE == "live" and not self.is_live_configured:
            raise ValueError("Live mode requires both Supabase API keys and project URL.")
        if self.AUTH_MODE == "mock" and not self.mock_auth_enabled:
            raise ValueError("Mock mode is restricted to development.")
        if len(self.OTP_PEPPER) < 32 or self.OTP_PEPPER == "unidrop-hmac-pepper-dev-key":
            raise ValueError("Configure a random OTP_PEPPER of at least 32 characters.")
        if self.mock_auth_enabled and (len(self.LOCAL_JWT_SECRET) < 32 or self.LOCAL_JWT_SECRET == "unidrop-local-dev-jwt-secret-not-for-production"):
            raise ValueError("Configure a random LOCAL_JWT_SECRET for mock mode.")
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


def _resolve_env_path() -> str:
    """Resolve the backend .env path independently of the current working directory."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", ".env"))


settings = Settings(_env_file=_resolve_env_path(), _env_file_encoding="utf-8")