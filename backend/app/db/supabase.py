"""Supabase REST and local mock database integration."""

import asyncio
from datetime import datetime, timezone
import json
import logging
import math
import os
import re
from typing import Annotated, Any, Dict, List, Optional
import uuid
import httpx
from pydantic import AwareDatetime, BaseModel, BeforeValidator, Field, ValidationError

from app.core.config import settings
from app.models.parcel import (
    ALLOWED_STATUS_TRANSITIONS,
    RESERVED_WORKFLOW_STATUSES,
    ParcelFilterParams,
    ParcelStatus,
    ParcelSummary,
)
from app.models.user import UserProfile, UserRole
from app.services.timetable import Lecture

logger = logging.getLogger("unidrop.db")


class DuplicateTrackingError(Exception):
    """Raised when attempting to register a parcel with an existing tracking number."""


class StudentNotFoundError(Exception):
    """Raised when the selected student ID does not exist in the directory."""


class InvalidLoginCredentials(Exception):
    """Supabase rejected the supplied credentials."""


class DatabaseOperationError(Exception):
    """Raised when a live or atomic database operation fails."""


class ParcelNotFoundError(Exception):
    """Raised when a target parcel ID does not exist."""


class InvalidStatusTransitionError(Exception):
    """Raised when a requested parcel status transition violates lifecycle rules."""


class ConcurrentStatusConflictError(Exception):
    """Raised when a concurrent update conflicts with expected parcel status."""


def _timestamp_string(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected a timestamp string.")
    return value


_LiveTimestamp = Annotated[AwareDatetime, BeforeValidator(_timestamp_string)]


class _LiveParcelRow(ParcelSummary):
    id: uuid.UUID
    courier_partner: str = Field()
    recipient_id: Optional[uuid.UUID] = Field()
    received_at: _LiveTimestamp = Field()
    updated_at: _LiveTimestamp = Field()


class _LiveRegistrationResult(BaseModel):
    id: uuid.UUID
    tracking_number: str = Field(min_length=3)
    status: ParcelStatus
    recipient_id: uuid.UUID
    registered_by: uuid.UUID
    received_at: _LiveTimestamp = Field()


class _LiveStatusResult(BaseModel):
    id: uuid.UUID
    tracking_number: Optional[str] = None
    previous_status: ParcelStatus
    status: ParcelStatus
    changed_by: uuid.UUID
    change_reason: str = Field(min_length=3, max_length=500)
    updated_at: _LiveTimestamp = Field()


def _read_parcel_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except (ValueError, RecursionError) as exc:
        raise DatabaseOperationError("Parcel database response contains invalid JSON.") from exc


def _validate_parcel_row(model: type[BaseModel], row: Any) -> BaseModel:
    if not isinstance(row, dict):
        raise DatabaseOperationError("Parcel database response must contain objects.")
    try:
        return model.model_validate(row)
    except ValidationError:
        raise DatabaseOperationError("Parcel database response contains invalid fields.") from None


def _read_parcel_rows(response: httpx.Response) -> List[Dict[str, Any]]:
    rows = _read_parcel_json(response)
    if not isinstance(rows, list):
        raise DatabaseOperationError("Parcel database response must contain a list.")
    for row in rows:
        _validate_parcel_row(_LiveParcelRow, row)
    return rows


def _read_rpc_row(response: httpx.Response) -> Dict[str, Any]:
    row = _read_parcel_json(response)
    if not isinstance(row, dict):
        raise DatabaseOperationError("Parcel RPC response must contain an object.")
    row.setdefault("id", row.get("parcel_id"))
    if "parcel_id" in row and row["parcel_id"] != row["id"]:
        raise DatabaseOperationError("Parcel RPC response contains conflicting IDs.")
    return row


def _read_rpc_error(response: httpx.Response) -> tuple[str, str]:
    error = _read_parcel_json(response)
    if not isinstance(error, dict) or not isinstance(error.get("message"), str):
        raise DatabaseOperationError("Parcel RPC returned an invalid error response.")
    code = error.get("code", "")
    if not isinstance(code, str):
        raise DatabaseOperationError("Parcel RPC returned an invalid error code.")
    return code, error["message"]


class SupabaseDatabaseClient:
    """Database client abstracting live Supabase connection with synthetic mock fallback."""

    def __init__(self):
        self._mock_data: Optional[Dict[str, Any]] = None
        self._mock_user_profiles: Dict[str, UserProfile] = {}
        self._registration_lock = asyncio.Lock()
        self._init_mock_store()

    def _base_url(self) -> str:
        """Return the Supabase project root URL (no trailing slash)."""
        return settings.SUPABASE_URL.rstrip("/")

    def _rest_url(self, table: str) -> str:
        return f"{self._base_url()}/rest/v1/{table}"

    def _rpc_url(self, fn_name: str) -> str:
        return f"{self._base_url()}/rest/v1/rpc/{fn_name}"

    def _auth_url(self, path: str = "") -> str:
        """GoTrue Auth endpoint URL.  Auth is always at /auth/v1/... (unchanged)."""
        return f"{self._base_url()}/auth/v1{path}"

    def is_live_configured(self) -> bool:
        return settings.auth_mode_effective == "live" and settings.is_live_configured

    def _get_auth_headers(self, privileged: bool = True) -> Dict[str, str]:
        key = settings.secret_key if privileged else settings.publishable_key
        headers = {"apikey": key, "Content-Type": "application/json"}
        if key.count(".") == 2:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    async def authenticate_with_supabase(self, email: str, password: str) -> Dict[str, Any]:
        """Authenticate user against real Supabase GoTrue Auth endpoint."""
        if not self.is_live_configured():
            raise RuntimeError("Live Supabase credentials not configured.")

        url = self._auth_url("/token?grant_type=password")
        headers = {
            "apikey": settings.publishable_key or settings.secret_key,
            "Content-Type": "application/json",
        }
        payload = {"email": email.strip().lower(), "password": password}

        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(url, json=payload, headers=headers)
            if res.status_code == 200:
                return res.json()
            if res.status_code in (400, 401, 403, 422):
                try:
                    error_data = res.json()
                except ValueError:
                    error_data = None
                if isinstance(error_data, dict) and error_data.get("error_code") in (
                    "invalid_credentials", "email_not_confirmed", "user_banned",
                ):
                    raise InvalidLoginCredentials()
            raise DatabaseOperationError("Authentication upstream unavailable.")

    def _init_mock_store(self):
        """Initialize in-memory mock repository from synthetic dataset."""
        try:
            data_file = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "data",
                "mock_students.json",
            )
            if os.path.exists(data_file):
                with open(data_file, "r", encoding="utf-8") as f:
                    self._mock_data = json.load(f)
            else:
                self._mock_data = {"students": [], "parcels": [], "hostels": [], "schedules": []}
        except Exception as e:
            logger.warning("Could not load mock_students.json: %s", e)
            self._mock_data = {"students": [], "parcels": [], "hostels": [], "schedules": []}

        # Initialize Default Demo Profiles
        demo_profiles = [
            UserProfile(
                id="00000000-0000-0000-0000-000000000001",
                email="admin@example.com",
                full_name="Prof. Admin (Campus Security)",
                role=UserRole.ADMIN,
                phone=None,
            ),
            UserProfile(
                id="00000000-0000-0000-0000-000000000002",
                email="hubstaff@example.com",
                full_name="Main Gate Hub Operator",
                role=UserRole.HUB_STAFF,
                phone=None,
            ),
            UserProfile(
                id="00000000-0000-0000-0000-000000000003",
                email="student101@example.com",
                full_name="Aarav Sharma",
                role=UserRole.STUDENT,
                phone=None,
                roll_number="211500101",
                student_id="a5d5e630-5078-546c-bf41-10ff59322250",
                hostel_block="Hostel Block A (Boys)",
                room_number="B-200",
            ),
        ]
        for p in demo_profiles:
            self._mock_user_profiles[p.id] = p
            self._mock_user_profiles[p.email] = p

    async def check_connection(self) -> Dict[str, Any]:
        """Check authenticated REST connectivity."""
        if settings.mock_auth_enabled:
            return {
                "live_connected": False,
                "mode": "simulated_mock",
                "supabase_url": settings.SUPABASE_URL,
                "detail": (
                    "Live Supabase credentials are placeholder. Running in local simulated "
                    "database mode with 50 synthetic GLA University student profiles."
                ),
            }

        if not self.is_live_configured():
            raise RuntimeError("Live database configuration unavailable.")
        try:
            headers = self._get_auth_headers(privileged=True)
            async with httpx.AsyncClient(timeout=4.0) as client:
                res = await client.get(self._rest_url(""), headers=headers)
                if res.status_code == 200:
                    is_postgrest_root = "swagger" in res.text or "openapi" in res.text.lower()
                    return {
                        "live_connected": True,
                        "mode": "live_supabase",
                        "supabase_url": settings.SUPABASE_URL,
                        "status_code": res.status_code,
                        "gateway": "new_unified" if is_postgrest_root else "standard",
                        "detail": "Authenticated REST root reachable; table access not yet verified.",
                    }
                return {
                    "live_connected": False,
                    "mode": "live_supabase",
                    "supabase_url": settings.SUPABASE_URL,
                    "status_code": res.status_code,
                    "detail": f"Supabase responded with unexpected status code {res.status_code}",
                }
        except Exception as e:
            return {
                "live_connected": False,
                "mode": "live_supabase",
                "supabase_url": settings.SUPABASE_URL,
                "error": str(e),
                "detail": f"Could not connect to Supabase: {str(e)}",
            }

    async def _build_live_profile(self, client, headers, row) -> UserProfile:
        profile = UserProfile(
            id=row["id"], email=row["email"], full_name=row["full_name"],
            role=UserRole(row["role"]), phone=row.get("phone"),
        )
        if profile.role != UserRole.STUDENT:
            return profile
        response = await client.get(
            self._rest_url("students"),
            params={"user_id": f"eq.{profile.id}",
                    "select": "id,full_name,roll_number,room_number,hostel_id", "limit": 2},
            headers=headers,
        )
        response.raise_for_status()
        students = response.json()
        if not students:
            return profile
        if len(students) != 1:
            raise RuntimeError("Ambiguous student mapping")
        student = students[0]
        profile.student_id = student["id"]
        profile.full_name = student["full_name"]
        profile.roll_number = student["roll_number"]
        profile.room_number = student.get("room_number")
        if student.get("hostel_id"):
            response = await client.get(
                self._rest_url("hostel_blocks"),
                params={"id": f"eq.{student['hostel_id']}", "select": "block_name"},
                headers=headers,
            )
            response.raise_for_status()
            hostels = response.json()
            if hostels:
                profile.hostel_block = hostels[0]["block_name"]
        return profile

    async def get_user_profile(self, user_id: str) -> Optional[UserProfile]:
        """Retrieve user profile by UUID."""
        if settings.mock_auth_enabled:
            return self._mock_user_profiles.get(user_id)

        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")
        try:
            headers = self._get_auth_headers(privileged=True)
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    self._rest_url("user_profiles"),
                    params={"id": f"eq.{user_id}", "select": "*"},
                    headers=headers,
                )
                res.raise_for_status()
                rows = res.json()
                if not isinstance(rows, list) or len(rows) > 1:
                    raise ValueError("Unexpected profile query result.")
                if not rows:
                    return None
                row = rows[0]
                if not isinstance(row, dict) or row.get("id") != user_id:
                    raise ValueError("Unexpected profile identity.")
                return await self._build_live_profile(client, headers, row)
        except Exception as exc:
            category = type(exc).__name__
            upstream = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            logger.warning("Live profile lookup failed: category=%s upstream_status=%s", category, upstream)
            raise DatabaseOperationError("Profile lookup unavailable.") from None

    async def get_user_profile_by_email(self, email: str) -> Optional[UserProfile]:
        """Retrieve user profile by email."""
        if settings.mock_auth_enabled:
            return self._mock_user_profiles.get(email.lower())

        if not self.is_live_configured():
            raise RuntimeError("Live database configuration unavailable.")
        try:
            headers = self._get_auth_headers(privileged=True)
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    self._rest_url("user_profiles"),
                    params={"email": f"eq.{email.lower()}", "select": "*"},
                    headers=headers,
                )
                if res.status_code == 200 and res.json():
                    row = res.json()[0]
                    return await self._build_live_profile(client, headers, row)
                return None
        except Exception as e:
            logger.error("Error querying live Supabase for email=%s: %s", email, e)
            return None

    async def list_students(self, limit: int = 50) -> List[Dict[str, Any]]:
        """List students with pagination."""
        if settings.mock_auth_enabled:
            return self._mock_data.get("students", [])[:limit]

        if not self.is_live_configured():
            raise RuntimeError("Live database configuration unavailable.")
        try:
            headers = self._get_auth_headers(privileged=True)
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    self._rest_url("students"),
                    params={"limit": limit, "select": "*"},
                    headers=headers,
                )
                if res.status_code == 200:
                    return res.json()
                raise RuntimeError(f"Live database students query returned status {res.status_code}: {res.text}")
        except Exception as e:
            logger.error("Error querying live students: %s", e)
            raise RuntimeError(f"Live database student directory query failed: {e}") from e

    async def list_parcels(self, recipient_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """List parcels, optionally filtered by student recipient."""
        if settings.mock_auth_enabled:
            parcels = self._mock_data.get("parcels", [])
            if recipient_id:
                return [p for p in parcels if p.get("recipient_id") == recipient_id]
            return parcels

        if not self.is_live_configured():
            raise RuntimeError("Live database configuration unavailable.")
        try:
            headers = self._get_auth_headers(privileged=True)
            async with httpx.AsyncClient(timeout=5.0) as client:
                params = {"select": "*"}
                if recipient_id:
                    params["recipient_id"] = f"eq.{recipient_id}"
                res = await client.get(
                    self._rest_url("parcels"),
                    params=params,
                    headers=headers,
                )
                if res.status_code == 200:
                    return res.json()
                return []
        except Exception as e:
            logger.error("Error querying live parcels: %s", e)
            return []

    async def get_student_by_id(self, student_id: str) -> Optional[Dict[str, Any]]:
        """Look up a single authoritative student record by UUID."""
        if settings.mock_auth_enabled:
            for s in self._mock_data.get("students", []):
                if str(s.get("id")) == str(student_id):
                    return s
            return None

        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")
        try:
            headers = self._get_auth_headers(privileged=True)
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    self._rest_url("students"),
                    params={"id": f"eq.{student_id}", "select": "id,roll_number,full_name,hostel_id,room_number", "limit": 1},
                    headers=headers,
                )
                if res.status_code != 200:
                    raise DatabaseOperationError(f"Live student lookup failed with status {res.status_code}")
                rows = res.json()
                return rows[0] if rows else None
        except DatabaseOperationError:
            raise
        except Exception as exc:
            logger.error("Live student lookup failed: %s", exc)
            raise DatabaseOperationError(f"Live student lookup failed: {exc}") from exc

    async def _scheduling_request(self, method: str, url: str, **kwargs) -> Any:
        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                response = await client.request(method, url, headers=self._get_auth_headers(privileged=True), **kwargs)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise DatabaseOperationError("Scheduling database request failed.") from exc

    async def get_student_lectures(self, student_id: str) -> list[Lecture]:
        """Get active weekly classes for an authoritative directory UUID."""
        lectures = []
        mock_mode = settings.mock_auth_enabled

        offset = 0
        while True:
            rows = self._mock_data.get("schedules", []) if mock_mode else await self._scheduling_request(
                "GET", self._rest_url("class_schedules"), params={
                    "student_id": f"eq.{student_id}", "is_active": "eq.true",
                    "select": "id,student_id,day_of_week,subject_name,start_time,end_time,room_or_lab,faculty_name,is_active",
                    "order": "day_of_week.asc,start_time.asc,id.asc",
                    "limit": 100, "offset": offset,
                },
            )
            if not isinstance(rows, list):
                raise DatabaseOperationError("Invalid timetable response.")
            for row in rows:
                if not isinstance(row, dict):
                    raise DatabaseOperationError("Invalid timetable record.")
                if row.get("student_id") != student_id or row.get("is_active") is not True:
                    if mock_mode:
                        continue
                    raise DatabaseOperationError("Unexpected timetable record.")
                try:
                    lectures.append(Lecture.model_validate(row))
                except ValidationError:
                    raise DatabaseOperationError("Invalid timetable record.") from None

            if mock_mode or len(rows) < 100:
                break
            offset += len(rows)

        return sorted(lectures, key=lambda lecture: (lecture.day_of_week, lecture.start_time, lecture.subject_name))

    def _mock_pickup_phone(self, student_id: str | None) -> str:
        student = next((row for row in self._mock_data.get("students", []) if row["id"] == student_id), {})
        return (student.get("phone") or "").strip()

    @staticmethod
    def _pickup_is_retryable(job: dict) -> bool:
        return job["delivery_status"] == "pending" or (
            job["delivery_status"] == "failed" and job.get("failure_reason") == "missing_recipient_phone"
        )

    async def list_pending_pickup_notifications(self, after: str | None = None) -> list[dict]:
        """List eligible jobs by UUID. Phone and message fields stay in the database."""
        if settings.mock_auth_enabled:
            parcels = {parcel["id"]: parcel for parcel in self._mock_data.get("parcels", [])}
            rows = []
            for job in self._mock_data.get("notifications", []):
                parcel = parcels.get(job["parcel_id"])
                if (
                    job.get("message_template_name") == "parcel_ready_pickup"
                    and self._pickup_is_retryable(job)
                    and (after is None or job["id"] > after)
                    and parcel and parcel["status"] == ParcelStatus.READY_FOR_PICKUP
                    and parcel.get("recipient_id") == job["student_id"]
                    and self._mock_pickup_phone(job["student_id"])
                ):
                    rows.append({
                        "id": job["id"], "student_id": job["student_id"],
                        "parcel": {"updated_at": parcel["updated_at"]},
                    })
            return sorted(rows, key=lambda row: row["id"])[:100]

        rows = await self._scheduling_request(
            "POST", self._rpc_url("list_pending_pickup_schedules"), json={"p_after": after},
        )
        if not isinstance(rows, list):
            raise DatabaseOperationError("Invalid pending notifications response.")
        return rows

    async def finalize_pickup_schedule(
        self, notification_id: str, ready_at: datetime, scheduled_for: datetime,
    ) -> bool:
        """Resolve a pending job once, conditional on the original readiness state."""
        if settings.mock_auth_enabled:
            async with self._registration_lock:
                for job in self._mock_data.get("notifications", []):
                    if (job["id"] != notification_id or job.get("message_template_name") != "parcel_ready_pickup"
                        or not self._pickup_is_retryable(job)):
                        continue
                    parcel = next((row for row in self._mock_data["parcels"] if row["id"] == job["parcel_id"]), None)
                    if (
                        parcel and parcel["status"] == ParcelStatus.READY_FOR_PICKUP
                        and parcel.get("recipient_id") == job["student_id"]
                        and datetime.fromisoformat(parcel["updated_at"]) == ready_at
                    ):
                        phone = self._mock_pickup_phone(job["student_id"])
                        if not phone:
                            job.update(recipient_phone="", delivery_status="failed", failure_reason="missing_recipient_phone")
                            return False
                        job.update(recipient_phone=phone, delivery_status="scheduled", failure_reason=None,
                                   scheduled_for=max(ready_at, scheduled_for).isoformat())
                        return True
                return False

        result = await self._scheduling_request(
            "POST", self._rpc_url("finalize_pickup_notification_schedule"), json={
                "p_notification_id": notification_id, "p_ready_at": ready_at.isoformat(),
                "p_scheduled_for": scheduled_for.isoformat(),
            },
        )
        if type(result) is not bool:
            raise DatabaseOperationError("Invalid notification scheduling response.")
        return result

    def _update_mock_pickup_queue(self, parcel: dict, now_iso: str) -> None:
        notifications = self._mock_data.setdefault("notifications", [])
        job = next((
            row for row in notifications
            if row["parcel_id"] == parcel["id"] and row.get("message_template_name") == "parcel_ready_pickup"
        ), None)
        if parcel["status"] != ParcelStatus.READY_FOR_PICKUP:
            if job and (self._pickup_is_retryable(job) or job["delivery_status"] == "scheduled"):
                job.update(delivery_status="failed", failure_reason="parcel_not_ready")
            return

        student_id = parcel.get("recipient_id")
        if not any(row["id"] == student_id for row in self._mock_data.get("students", [])):
            return
        if job is None:
            job = {
                "id": str(uuid.uuid4()), "parcel_id": parcel["id"],
                "message_template_name": "parcel_ready_pickup", "delivery_status": "pending",
            }
            notifications.append(job)
        if (self._pickup_is_retryable(job) or job["delivery_status"] == "scheduled"
            or job.get("failure_reason") == "parcel_not_ready"):
            phone = self._mock_pickup_phone(student_id)
            job.update(
                student_id=student_id, recipient_phone=phone, scheduled_for=now_iso,
                delivery_status="pending" if phone else "failed",
                failure_reason=None if phone else "missing_recipient_phone",
            )

    def _append_mock_audit_log(self, audit_record: Dict[str, Any]) -> None:
        """Append an audit log record to the in-memory mock store."""
        self._mock_data.setdefault("parcel_audit_logs", []).append(audit_record)

    async def register_parcel_atomic(
        self,
        *,
        tracking_number: str,
        courier_partner: str,
        recipient_id: str,
        recipient_name_raw: Optional[str],
        recipient_phone_raw: Optional[str],
        raw_ocr_text: Optional[str],
        ocr_confidence: Optional[float],
        intake_by: str,
        audit_metadata: Optional[Dict[str, Any]] = None,
        expected_parcel_id: str | None = None,
        prepaid: bool = False,
    ) -> Dict[str, Any]:
        """Atomically register a verified parcel and its initial audit log entry."""
        norm_tracking = tracking_number.strip().upper()
        now_iso = datetime.now(timezone.utc).isoformat()

        if settings.mock_auth_enabled:
            if expected_parcel_id is not None:
                raise DatabaseOperationError("Expected matching requires the database RPC.")
            async with self._registration_lock:
                student = await self.get_student_by_id(recipient_id)
                if not student:
                    raise StudentNotFoundError(f"Student '{recipient_id}' not found in directory.")

                parcels = self._mock_data.setdefault("parcels", [])
                for existing in parcels:
                    existing_trk = str(existing.get("tracking_number") or "").strip().upper()
                    if existing_trk and existing_trk == norm_tracking:
                        raise DuplicateTrackingError(
                            f"Parcel with tracking number '{norm_tracking}' is already registered."
                        )

                parcel_id = str(uuid.uuid4())
                parcel_record = {
                    "id": parcel_id,
                    "tracking_number": norm_tracking,
                    "courier_partner": courier_partner,
                    "recipient_id": student["id"],
                    "recipient_name_raw": recipient_name_raw,
                    "recipient_phone_raw": recipient_phone_raw,
                    "raw_ocr_text": raw_ocr_text,
                    "ocr_confidence": ocr_confidence,
                    "status": "verified",
                    **({"payment_type": "prepaid"} if prepaid else {}),
                    "hostel_block_id": student.get("hostel_id"),
                    "intake_by": intake_by,
                    "received_at": now_iso,
                    "created_at": now_iso,
                    "updated_at": now_iso,
                }
                audit_record = {
                    "id": str(uuid.uuid4()),
                    "parcel_id": parcel_id,
                    "previous_status": None,
                    "new_status": "verified",
                    "changed_by": intake_by,
                    "change_reason": "Staff confirmed OCR parcel registration",
                    "metadata": audit_metadata or {},
                    "created_at": now_iso,
                }

                parcels.append(parcel_record)
                try:
                    self._append_mock_audit_log(audit_record)
                except Exception as exc:
                    # Rollback parcel insertion to preserve atomicity
                    if parcel_record in parcels:
                        parcels.remove(parcel_record)
                    raise DatabaseOperationError(f"Audit log creation failed; parcel rolled back: {exc}") from exc

                return parcel_record

        # Live Supabase mode — single atomic RPC call, never fall back to mock data
        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")

        try:
            recipient_uuid = str(uuid.UUID(str(recipient_id).strip()))
            intake_uuid = str(uuid.UUID(str(intake_by).strip()))
        except ValueError as exc:
            raise DatabaseOperationError(f"Invalid UUID parameter for parcel registration: {exc}") from exc

        headers = self._get_auth_headers(privileged=True)
        rpc_payload = {
            "p_tracking_number": norm_tracking,
            "p_courier_partner": courier_partner,
            "p_recipient_id": recipient_uuid,
            "p_recipient_name_raw": recipient_name_raw,
            "p_recipient_phone_raw": recipient_phone_raw,
            "p_raw_ocr_text": raw_ocr_text,
            "p_ocr_confidence": ocr_confidence,
            "p_intake_by": intake_uuid,
            "p_audit_metadata": audit_metadata or {},
        }

        rpc_name = "register_parcel_with_audit"
        if prepaid:
            rpc_name = "register_prepaid_parcel"
            rpc_payload["p_expected_id"] = expected_parcel_id
        elif expected_parcel_id is not None:
            rpc_name = "register_expected_parcel_with_audit"
            rpc_payload["p_expected_id"] = expected_parcel_id

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(
                    self._rpc_url(rpc_name),
                    json=rpc_payload,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            logger.error("Live parcel registration RPC timed out: %s", exc)
            raise DatabaseOperationError("Database registration request timed out.") from exc
        except httpx.HTTPError as exc:
            logger.error("Live parcel registration RPC transport error: %s", exc)
            raise DatabaseOperationError("Database registration request failed.") from exc

        if res.status_code not in (200, 201):
            code, message = _read_rpc_error(res)
            if message in ("EXPECTED_MATCH_CONFLICT", "COD_CONFLICT"):
                raise ConcurrentStatusConflictError("Expected parcel is no longer eligible or does not match.")
            if res.status_code == 409 or code == "23505" or message == "DUPLICATE_TRACKING_NUMBER":
                raise DuplicateTrackingError(
                    f"Parcel with tracking number '{norm_tracking}' is already registered."
                )
            if message == "STUDENT_NOT_FOUND":
                raise StudentNotFoundError(f"Student '{recipient_uuid}' not found in directory.")
            raise DatabaseOperationError(f"Parcel registration RPC failed with status {res.status_code}")

        parcel_record = _read_rpc_row(res)
        result = _validate_parcel_row(_LiveRegistrationResult, parcel_record)
        if (
            str(result.recipient_id) != recipient_uuid
            or str(result.registered_by) != intake_uuid
            or result.status != ParcelStatus.VERIFIED
            or result.tracking_number != norm_tracking
        ):
            raise DatabaseOperationError("Parcel registration RPC returned an unexpected record.")
        return parcel_record

    _PARCEL_PUBLIC_SELECT = (
        "id,tracking_number,courier_partner,recipient_id,status,"
        "shelf_location,hostel_block_id,exception_reason,received_at,updated_at"
    )

    @staticmethod
    def _sanitize_ilike(value: str) -> str:
        """Strip characters that could alter PostgREST filter syntax."""
        return re.sub(r"[*,()]", "", value).strip()

    async def list_parcels_filtered(self, filters: ParcelFilterParams) -> Dict[str, Any]:
        """List parcels with server-side filtering, deterministic sorting, and pagination."""
        if settings.mock_auth_enabled:
            parcels = list(self._mock_data.get("parcels", []))
            if filters.recipient_id:
                target_rid = str(filters.recipient_id)
                parcels = [p for p in parcels if str(p.get("recipient_id") or "") == target_rid]
            if filters.search:
                q = filters.search.strip().lower()
                parcels = [
                    p for p in parcels
                    if q in str(p.get("tracking_number") or "").lower()
                ]
            if filters.status:
                parcels = [p for p in parcels if str(p.get("status")) == filters.status.value]
            if filters.courier:
                c_q = filters.courier.strip().lower()
                parcels = [
                    p for p in parcels
                    if c_q in str(p.get("courier_partner") or "").lower()
                ]
            if filters.date_from:
                df_str = filters.date_from.isoformat()
                parcels = [
                    p for p in parcels
                    if str(p.get("received_at") or "")[:10] >= df_str
                ]
            if filters.date_to:
                dt_str = filters.date_to.isoformat()
                parcels = [
                    p for p in parcels
                    if str(p.get("received_at") or "")[:10] <= dt_str
                ]

            reverse = filters.sort_order == "desc"
            sort_field = filters.sort_by
            parcels.sort(
                key=lambda p: (str(p.get(sort_field) or ""), str(p.get("id") or "")),
                reverse=reverse,
            )

            total = len(parcels)
            total_pages = max(1, math.ceil(total / filters.page_size)) if total > 0 else 0
            start = (filters.page - 1) * filters.page_size
            end = start + filters.page_size
            return {
                "items": parcels[start:end],
                "total": total,
                "page": filters.page,
                "page_size": filters.page_size,
                "total_pages": total_pages,
            }

        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")

        headers = self._get_auth_headers(privileged=True)
        headers["Prefer"] = "count=exact"
        offset = (filters.page - 1) * filters.page_size
        params: List[tuple[str, str]] = [
            ("select", self._PARCEL_PUBLIC_SELECT),
            ("order", f"{filters.sort_by}.{filters.sort_order},id.{filters.sort_order}"),
            ("limit", str(filters.page_size)),
            ("offset", str(offset)),
        ]
        if filters.recipient_id:
            params.append(("recipient_id", f"eq.{filters.recipient_id}"))
        if filters.search:
            safe_q = self._sanitize_ilike(filters.search)
            if safe_q:
                params.append(("tracking_number", f"ilike.*{safe_q}*"))
        if filters.status:
            params.append(("status", f"eq.{filters.status.value}"))
        if filters.courier:
            safe_c = self._sanitize_ilike(filters.courier)
            if safe_c:
                params.append(("courier_partner", f"ilike.*{safe_c}*"))
        if filters.date_from:
            params.append(("received_at", f"gte.{filters.date_from.isoformat()}T00:00:00Z"))
        if filters.date_to:
            params.append(("received_at", f"lte.{filters.date_to.isoformat()}T23:59:59.999999Z"))

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(self._rest_url("parcels"), params=params, headers=headers)
        except httpx.TimeoutException as exc:
            logger.error("Live parcel list query timed out: %s", exc)
            raise DatabaseOperationError("Database parcel query timed out.") from exc
        except httpx.HTTPError as exc:
            logger.error("Live parcel list query failed: %s", exc)
            raise DatabaseOperationError("Database parcel query failed.") from exc

        if res.status_code not in (200, 206):
            raise DatabaseOperationError(f"Live parcel query failed with status {res.status_code}")

        items = _read_parcel_rows(res)
        if filters.recipient_id and any(row["recipient_id"] != str(filters.recipient_id) for row in items):
            raise DatabaseOperationError("Parcel list returned an unexpected recipient.")

        content_range = res.headers.get("content-range", "")
        match = re.fullmatch(r"(\*|[0-9]+-[0-9]+)/([0-9]{1,19})", content_range)
        if match is None:
            raise DatabaseOperationError("Parcel list returned an invalid exact count.")
        total = int(match[2])
        if len(items) > filters.page_size or len(items) > max(0, total - offset):
            raise DatabaseOperationError("Parcel list returned an inconsistent count.")
        expected_range = f"{offset}-{offset + len(items) - 1}" if items else "*"
        if match[1] != expected_range:
            raise DatabaseOperationError("Parcel list returned an inconsistent range.")
        total_pages = (total + filters.page_size - 1) // filters.page_size
        return {
            "items": items,
            "total": total,
            "page": filters.page,
            "page_size": filters.page_size,
            "total_pages": total_pages,
        }

    async def get_parcel_by_id(self, parcel_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single parcel by UUID with privacy-safe field projection."""
        try:
            parcel_uuid = str(uuid.UUID(str(parcel_id).strip()))
        except ValueError as exc:
            raise DatabaseOperationError(f"Invalid parcel UUID: {exc}") from exc

        if settings.mock_auth_enabled:
            for p in self._mock_data.get("parcels", []):
                if str(p.get("id")) == parcel_uuid:
                    return dict(p)
            return None

        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")

        headers = self._get_auth_headers(privileged=True)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(
                    self._rest_url("parcels"),
                    params={"id": f"eq.{parcel_uuid}", "select": self._PARCEL_PUBLIC_SELECT, "limit": 1},
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            logger.error("Live parcel lookup timed out: %s", exc)
            raise DatabaseOperationError("Database parcel lookup timed out.") from exc
        except httpx.HTTPError as exc:
            logger.error("Live parcel lookup failed: %s", exc)
            raise DatabaseOperationError("Database parcel lookup failed.") from exc

        if res.status_code != 200:
            raise DatabaseOperationError(f"Live parcel lookup failed with status {res.status_code}")
        rows = _read_parcel_rows(res)
        if len(rows) > 1 or (rows and rows[0]["id"] != parcel_uuid):
            raise DatabaseOperationError("Parcel lookup returned an unexpected record.")
        return rows[0] if rows else None

    async def update_parcel_status_atomic(
        self,
        *,
        parcel_id: str,
        new_status: ParcelStatus,
        changed_by: str,
        change_reason: str,
        expected_status: Optional[ParcelStatus] = None,
        shelf_location: Optional[str] = None,
        exception_reason: Optional[str] = None,
        audit_metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Atomically transition parcel status and create an audit log entry."""
        try:
            parcel_uuid = str(uuid.UUID(str(parcel_id).strip()))
            staff_uuid = str(uuid.UUID(str(changed_by).strip()))
        except ValueError as exc:
            raise DatabaseOperationError(f"Invalid UUID parameter: {exc}") from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        clean_reason = change_reason.strip()
        if len(clean_reason) < 3 or len(change_reason) > 500:
            raise DatabaseOperationError("Invalid parcel status change reason.")
        if new_status is None or new_status in RESERVED_WORKFLOW_STATUSES:
            raise InvalidStatusTransitionError("Requested status transition is not permitted.")

        if settings.mock_auth_enabled:
            async with self._registration_lock:
                parcels = self._mock_data.setdefault("parcels", [])
                target_parcel = next((p for p in parcels if str(p.get("id")) == parcel_uuid), None)
                if not target_parcel:
                    raise ParcelNotFoundError(f"Parcel '{parcel_uuid}' not found.")

                current_status = ParcelStatus(str(target_parcel["status"]))
                if expected_status is not None and current_status != expected_status:
                    raise ConcurrentStatusConflictError(
                        f"Parcel status is '{current_status.value}', expected '{expected_status.value}'."
                    )

                allowed_targets = ALLOWED_STATUS_TRANSITIONS.get(current_status, set())
                if new_status not in allowed_targets:
                    raise InvalidStatusTransitionError(
                        f"Transition from '{current_status.value}' to '{new_status.value}' is not permitted."
                    )

                prev_snapshot = dict(target_parcel)
                target_parcel["status"] = new_status.value
                if shelf_location and shelf_location.strip():
                    target_parcel["shelf_location"] = shelf_location.strip()
                if new_status == ParcelStatus.EXCEPTION:
                    target_parcel["exception_reason"] = (
                        exception_reason.strip() if exception_reason and exception_reason.strip() else clean_reason
                    )
                else:
                    target_parcel["exception_reason"] = None
                target_parcel["updated_at"] = now_iso

                audit_record = {
                    "id": str(uuid.uuid4()),
                    "parcel_id": parcel_uuid,
                    "previous_status": current_status.value,
                    "new_status": new_status.value,
                    "changed_by": staff_uuid,
                    "change_reason": clean_reason,
                    "metadata": audit_metadata or {},
                    "created_at": now_iso,
                }
                try:
                    self._append_mock_audit_log(audit_record)
                except Exception as exc:
                    target_parcel.clear()
                    target_parcel.update(prev_snapshot)
                    raise DatabaseOperationError(f"Audit log creation failed; status rolled back: {exc}") from exc

                if ParcelStatus.READY_FOR_PICKUP in (current_status, new_status):
                    self._update_mock_pickup_queue(target_parcel, now_iso)

                return {
                    "id": parcel_uuid,
                    "parcel_id": parcel_uuid,
                    "tracking_number": target_parcel.get("tracking_number"),
                    "previous_status": current_status.value,
                    "status": new_status.value,
                    "changed_by": staff_uuid,
                    "change_reason": clean_reason,
                    "updated_at": now_iso,
                }

        # Live Supabase mode — single atomic RPC call, never fall back to mock data
        if not self.is_live_configured():
            raise DatabaseOperationError("Live database configuration unavailable.")

        headers = self._get_auth_headers(privileged=True)
        rpc_payload = {
            "p_parcel_id": parcel_uuid,
            "p_new_status": new_status.value,
            "p_changed_by": staff_uuid,
            "p_change_reason": clean_reason,
            "p_expected_status": expected_status.value if expected_status else None,
            "p_shelf_location": shelf_location.strip() if shelf_location and shelf_location.strip() else None,
            "p_exception_reason": exception_reason.strip() if exception_reason and exception_reason.strip() else None,
            "p_audit_metadata": audit_metadata or {},
        }

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(
                    self._rpc_url("update_parcel_status_with_audit"),
                    json=rpc_payload,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            logger.error("Live parcel status RPC timed out: %s", exc)
            raise DatabaseOperationError("Database status update timed out.") from exc
        except httpx.HTTPError as exc:
            logger.error("Live parcel status RPC transport error: %s", exc)
            raise DatabaseOperationError("Database status update request failed.") from exc

        if res.status_code not in (200, 201):
            _, message = _read_rpc_error(res)
            if message == "PARCEL_NOT_FOUND":
                raise ParcelNotFoundError(f"Parcel '{parcel_uuid}' not found.")
            if message == "CONCURRENT_STATUS_CONFLICT":
                raise ConcurrentStatusConflictError("Parcel status was modified concurrently.")
            if message == "INVALID_STATUS_TRANSITION":
                raise InvalidStatusTransitionError("Requested status transition is not permitted.")
            raise DatabaseOperationError(f"Parcel status RPC failed with status {res.status_code}")

        row = _read_rpc_row(res)
        result = _validate_parcel_row(_LiveStatusResult, row)
        if (
            str(result.id) != parcel_uuid
            or str(result.changed_by) != staff_uuid
            or result.status != new_status
            or result.change_reason != clean_reason
            or (expected_status is not None and result.previous_status != expected_status)
            or new_status not in ALLOWED_STATUS_TRANSITIONS[result.previous_status]
        ):
            raise DatabaseOperationError("Parcel status RPC returned an unexpected record.")
        return row


# Global singleton database instance
db = SupabaseDatabaseClient()
