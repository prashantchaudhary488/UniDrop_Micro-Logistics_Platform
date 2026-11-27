"""Security utilities: Supabase JWT verification and Keyed HMAC-SHA256 OTP hashing."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
from typing import Any, Dict, Optional
from fastapi import HTTPException, status
import jwt
from jwt import PyJWKClient
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.core.config import settings

logger = logging.getLogger("unidrop.security")

_jwks_client: Optional[PyJWKClient] = None


def get_jwks_client() -> Optional[PyJWKClient]:
    """Retrieve or initialize PyJWKClient pointing to Supabase JWKS endpoint."""
    global _jwks_client
    url = settings.SUPABASE_URL.lower().strip()
    if not url or "your-project.supabase.co" in url or "example.com" in url:
        return None
    if _jwks_client is None:
        jwks_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
        _jwks_client = PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=3600)
    return _jwks_client


def create_access_token(
    subject: str,
    role: str,
    claims: Optional[Dict[str, Any]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed JWT token for mock mode only.

    Uses LOCAL_JWT_SECRET. These tokens are rejected in live mode because
    verify_supabase_jwt never accepts LOCAL_JWT_SECRET when live mode is active.
    """
    if not settings.mock_auth_enabled or not settings.LOCAL_JWT_SECRET:
        raise RuntimeError("LOCAL_JWT_SECRET is not configured.")
    now = datetime.now(timezone.utc)
    if expires_delta is not None:
        expire = now + expires_delta
    else:
        expire = now + timedelta(hours=8)

    payload = {
        "sub": subject,
        "aud": "authenticated",
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "unidrop-local-mock",
    }
    if claims:
        payload.update({k: v for k, v in claims.items() if k not in payload})

    encoded_jwt = jwt.encode(
        payload,
        settings.LOCAL_JWT_SECRET,
        algorithm="HS256",
    )
    return encoded_jwt


def verify_supabase_jwt(token: str) -> Dict[str, Any]:
    """Verify and decode a JWT access token.

    Live mode: validates genuine Supabase ES256 tokens via JWKS.
    Validates signature, expiration, issuer, audience, and required claims.
    Never accepts LOCAL_JWT_SECRET in live mode.
    Mock mode: accepts HS256 tokens signed with LOCAL_JWT_SECRET only.
    """
    try:
        if settings.auth_mode_effective == "live":
            if not settings.is_live_configured or jwt.get_unverified_header(token).get("alg") != "ES256":
                raise InvalidTokenError("Invalid live token")
            client = get_jwks_client()
            if client is None:
                raise InvalidTokenError("JWKS unavailable")
            key = client.get_signing_key_from_jwt(token).key
            issuer = settings.SUPABASE_URL.rstrip("/") + "/auth/v1"
            algorithms = ["ES256"]
        elif settings.mock_auth_enabled and settings.LOCAL_JWT_SECRET:
            key = settings.LOCAL_JWT_SECRET
            issuer = "unidrop-local-mock"
            algorithms = ["HS256"]
        else:
            raise InvalidTokenError("Authentication unavailable")
        payload = jwt.decode(token, key, algorithms=algorithms,
                             issuer=issuer, audience="authenticated",
                             options={"require": ["sub", "role", "iat", "exp", "iss", "aud"]})
        if not payload.get("sub"):
            raise InvalidTokenError("Missing subject")
        return payload
    except ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session has expired. Please log in again.")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid authentication token signature or format.")


def hash_otp(otp: str, pepper: Optional[str] = None) -> str:
    """Hash a numeric OTP using keyed HMAC-SHA256 with server-side pepper."""
    secret_pepper = (pepper or settings.OTP_PEPPER).encode("utf-8")
    otp_bytes = otp.strip().encode("utf-8")
    return hmac.new(secret_pepper, otp_bytes, hashlib.sha256).hexdigest()


def verify_otp(otp: str, expected_hash: str, pepper: Optional[str] = None) -> bool:
    """Verify an OTP against an expected HMAC-SHA256 hash using constant-time comparison."""
    calculated_hash = hash_otp(otp, pepper)
    return hmac.compare_digest(calculated_hash, expected_hash)