"""Health Check Endpoint."""

from datetime import datetime, timezone
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import settings

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str = Field(default="healthy", description="Service status indicator")
    app_name: str = Field(description="Name of the application")
    version: str = Field(description="Semantic version")
    environment: str = Field(description="Current deployment environment")
    timestamp: str = Field(description="Current UTC timestamp")


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service Health Check",
    description="Returns the operational status, application name, version, and environment.",
)
async def get_health() -> HealthResponse:
    """Retrieve operational status of the UniDrop API."""
    return HealthResponse(
        status="healthy",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
