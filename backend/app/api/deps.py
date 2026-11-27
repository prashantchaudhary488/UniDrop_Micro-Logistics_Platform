"""FastAPI Dependency Injection: JWT Authentication and RBAC Guards."""

import logging
from typing import Callable, List, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import verify_supabase_jwt
from app.db.supabase import DatabaseOperationError, db
from app.models.user import UserProfile, UserRole

logger = logging.getLogger("unidrop.deps")

bearer_scheme = HTTPBearer(
    bearerFormat="JWT",
    description="Sign in with the JSON login endpoint, then paste its access_token here.",
    auto_error=False,
)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> UserProfile:
    """Dependency verifying Supabase JWT and retrieving authenticated UserProfile.

    Roles are verified server-side against database records, never trusting
    unverified client claims. In live mode, mock tokens are rejected.
    """
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 1. Verify and decode JWT signature
    payload = verify_supabase_jwt(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token: missing subject (user_id).",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 2. Retrieve authoritative profile from database (Prevents role tampering)
    try:
        user_profile = await db.get_user_profile(user_id)
    except DatabaseOperationError:
        raise HTTPException(503, "Authentication profile service unavailable.") from None
    if not user_profile:
        raise HTTPException(status_code=401, detail="User profile not found in database.",
                            headers={"WWW-Authenticate": "Bearer"})

    return user_profile


def require_roles(allowed_roles: List[UserRole]) -> Callable:
    """RBAC Guard: Enforces that the authenticated user possesses an authorized role."""

    async def role_checker(
        current_user: UserProfile = Depends(get_current_user),
    ) -> UserProfile:
        try:
            role = UserRole(current_user.role)
        except (ValueError, TypeError):
            raise HTTPException(status_code=403, detail="Invalid account role.") from None
        if role not in allowed_roles:
            role_names = [r.value for r in allowed_roles]
            logger.warning(
                "Access denied for user %s (role: %s). Required: %s",
                current_user.email,
                role.value,
                role_names,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Action requires one of {role_names} privileges. Your role is '{role.value}'.",
            )
        return current_user

    return role_checker


require_admin = require_roles([UserRole.ADMIN])
require_hub_staff = require_roles([UserRole.HUB_STAFF, UserRole.ADMIN])
require_student = require_roles([UserRole.STUDENT, UserRole.ADMIN])