"""User and Authentication Domain Models."""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class UserRole(str, Enum):
    """Supported System User Roles."""
    STUDENT = "student"
    HUB_STAFF = "hub_staff"
    ADMIN = "admin"
    HOSTEL_RUNNER = "hostel_runner"


class UserProfile(BaseModel):
    """User profile model returned after authentication."""
    id: str
    email: EmailStr
    full_name: str
    role: UserRole
    phone: Optional[str] = None
    student_id: Optional[str] = None
    roll_number: Optional[str] = None
    hostel_block: Optional[str] = None
    room_number: Optional[str] = None


class LoginRequest(BaseModel):
    """Standard Email/Password Login Request."""
    email: EmailStr
    password: str = Field(min_length=6)


class DemoLoginRequest(BaseModel):
    """Quick Demo Role-Switching Login for Academic Evaluation."""
    role: UserRole


class TokenResponse(BaseModel):
    """Bearer Token Response Payload."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile
