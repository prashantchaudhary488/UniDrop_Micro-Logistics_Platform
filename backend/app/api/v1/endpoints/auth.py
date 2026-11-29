"""Authentication and Identity Endpoints."""

import asyncio
import logging
from time import monotonic

import httpx
from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, require_admin, require_hub_staff, require_student
from app.core.config import settings
from app.core.security import create_access_token
from app.db.supabase import InvalidLoginCredentials, db
from app.models.user import DemoLoginRequest, LoginRequest, TokenResponse, UserProfile, UserRole

logger = logging.getLogger("unidrop.auth")
router = APIRouter()
LOGIN_DEADLINE_SECONDS = 24


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="User Login (Email & Password)",
    description="Authenticates credentials against Supabase GoTrue Auth and returns session tokens.",
)
async def login(credentials: LoginRequest) -> TokenResponse:
    """Authenticate user with email and password."""
    email = credentials.email.lower().strip()

    # 1. LIVE SUPABASE AUTH: Authenticate against Supabase GoTrue endpoint
    if settings.auth_mode_effective == "live":
        started = monotonic()
        stage = "upstream_auth"
        try:
            async with asyncio.timeout(LOGIN_DEADLINE_SECONDS):
                auth_res = await db.authenticate_with_supabase(email, credentials.password)
                access_token = auth_res["access_token"]
                user_id = auth_res["user"]["id"]

                stage = "profile"
                user_profile = await db.get_user_profile(user_id)
                if not user_profile:
                    raise HTTPException(401, "Invalid email or password.")

                return TokenResponse(
                    access_token=access_token,
                    token_type="bearer",
                    expires_in=auth_res.get("expires_in", 3600),
                    user=user_profile,
                )
        except InvalidLoginCredentials:
            raise HTTPException(401, "Invalid email or password.") from None
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("Live login unavailable: stage=%s category=%s elapsed_ms=%d",
                           stage, type(exc).__name__, (monotonic() - started) * 1000)
            if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
                raise HTTPException(504, "Sign-in request timed out.") from None
            raise HTTPException(503, "Authentication service temporarily unavailable.") from None

    # 2. SIMULATED MOCK MODE: Only when explicitly enabled
    if not settings.mock_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not available in the current configuration.",
        )

    user_profile = await db.get_user_profile_by_email(email)
    if not user_profile:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials. User account does not exist.",
        )

    if credentials.password not in ("password123", "glauniversity"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    access_token = create_access_token(
        subject=user_profile.id,
        role=user_profile.role.value,
        claims={"email": user_profile.email, "full_name": user_profile.full_name},
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=28800,
        user=user_profile,
    )


@router.post(
    "/demo-login",
    response_model=TokenResponse,
    summary="Quick Demo Role Login",
    description="Allows instant role-switching among Student, Hub Staff, and Campus Administrator for evaluation.",
)
async def demo_login(req: DemoLoginRequest) -> TokenResponse:
    """One-click demo login. Disabled unless explicit local mock development mode is enabled."""
    if not settings.mock_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login is disabled in the current configuration.",
        )
    role_email_map = {
        UserRole.STUDENT: "student101@example.com",
        UserRole.HUB_STAFF: "hubstaff@example.com",
        UserRole.ADMIN: "admin@example.com",

    }
    target_email = role_email_map.get(req.role)
    if not target_email:
        raise HTTPException(status_code=400, detail="Unsupported demo role.")
    user_profile = await db.get_user_profile_by_email(target_email)

    if not user_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Demo profile for role '{req.role.value}' not found.",
        )

    access_token = create_access_token(
        subject=user_profile.id,
        role=user_profile.role.value,
        claims={"email": user_profile.email, "full_name": user_profile.full_name},
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=28800,
        user=user_profile,
    )


@router.get(
    "/me",
    response_model=UserProfile,
    summary="Get Current User Profile",
    description="Retrieves the authenticated user's profile and server-verified role from the database.",
)
async def get_me(current_user: UserProfile = Depends(get_current_user)) -> UserProfile:
    """Return profile of authenticated caller."""
    return current_user


@router.post(
    "/logout",
    summary="User Logout",
    description="Stateless logout invalidation endpoint.",
)
async def logout(current_user: UserProfile = Depends(get_current_user)) -> Dict[str, Any]:
    """Log out current user."""
    return {"success": True, "message": "Successfully logged out."}


@router.get(
    "/db-status",
    summary="Database Connection Status",
    description="Reports live Supabase connection status or explicit simulated mode.",
)
async def get_database_status() -> Dict[str, Any]:
    """Retrieve database connectivity status."""
    return {**await db.check_connection(), "demo_login_enabled": settings.mock_auth_enabled}


# ------------------------------------------------------------------------------
# Role-Protected Test Endpoints for Automated RBAC Verification
# ------------------------------------------------------------------------------

@router.get(
    "/student-only",
    summary="Student Protected Route",
    description="Requires student (or admin) authorization.",
)
async def student_only_route(current_user: UserProfile = Depends(require_student)) -> Dict[str, Any]:
    """Accessible only by students and admins."""
    return {
        "success": True,
        "message": f"Welcome student {current_user.full_name}",
        "roll_number": current_user.roll_number,
    }


@router.get(
    "/staff-only",
    summary="Hub Staff Protected Route",
    description="Requires hub staff or admin authorization.",
)
async def staff_only_route(current_user: UserProfile = Depends(require_hub_staff)) -> Dict[str, Any]:
    """Accessible only by hub staff and admins."""
    return {
        "success": True,
        "message": f"Hub operator terminal unlocked for {current_user.full_name}",
        "role": UserRole(current_user.role).value,
    }


@router.get(
    "/admin-only",
    summary="Campus Administrator Protected Route",
    description="Requires strict campus administrator privileges.",
)
async def admin_only_route(current_user: UserProfile = Depends(require_admin)) -> Dict[str, Any]:
    """Accessible strictly by campus administrators."""
    return {
        "success": True,
        "message": f"Campus admin governance console accessed by {current_user.full_name}",
        "role": UserRole(current_user.role).value,
    }