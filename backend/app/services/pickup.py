"""Mock-only dispatch and context-bound pickup verification."""

import asyncio
from datetime import datetime, timedelta, timezone
from secrets import compare_digest, randbelow, token_urlsafe
import signal
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ValidationError

from app.core.config import settings
from app.core.security import hash_otp
from app.db.supabase import DatabaseOperationError, db
from app.services.notification_scheduler import notification_due_at, schedule_pending_pickups


class PickupProvider(Protocol):
    async def prepare(self, idempotency_key: UUID, otp: str) -> None: ...


class MockWhatsApp:
    async def prepare(self, idempotency_key: UUID, otp: str) -> None:
        """The only mock delivery receipt is the atomic database commit."""
        return None


class DueJob(BaseModel):
    id: UUID
    student_id: UUID
    ready_at: AwareDatetime


class Credential(BaseModel):
    otp_hash: str
    otp_version: UUID
    recipient_id: UUID


async def pickup_rpc(name: str, **payload):
    if settings.mock_auth_enabled:
        raise DatabaseOperationError("Pickup persistence requires a configured database.")
    return await db._scheduling_request("POST", db._rpc_url(name), json=payload)


def otp_digest(otp: str, parcel_id: UUID, recipient_id: UUID, version: UUID) -> str:
    return hash_otp(f"parcel-pickup:v1:{parcel_id}:{recipient_id}:{version}:{otp}")


async def verify_pickup(parcel_id: UUID, otp: str, staff_id: str) -> str:
    raw = await pickup_rpc("read_pickup_otp", p_parcel=str(parcel_id))
    if raw is None:
        return "unavailable"
    try:
        credential = Credential.model_validate(raw)
    except ValidationError:
        raise DatabaseOperationError("Invalid pickup credential response.") from None

    match = compare_digest(
        otp_digest(otp, parcel_id, credential.recipient_id, credential.otp_version), credential.otp_hash,
    )
    result = await pickup_rpc(
        "complete_pickup_otp", p_parcel=str(parcel_id), p_staff=staff_id,
        p_version=str(credential.otp_version), p_match=match, p_cooldown=settings.OTP_COOLDOWN_SECONDS,
    )
    if result not in ("collected", "invalid", "locked", "expired", "unavailable"):
        raise DatabaseOperationError("Invalid pickup result.")
    return result


async def dispatch_due_pickups(provider: PickupProvider, stop: asyncio.Event | None = None) -> tuple[int, int]:
    dispatched = failures = 0
    cursor = None
    while stop is None or not stop.is_set():
        rows = await pickup_rpc("list_due_pickup_dispatch", p_after=cursor)
        if not isinstance(rows, list):
            raise DatabaseOperationError("Invalid pickup queue response.")
        if not rows:
            break
        previous = cursor
        for row in rows:
            if stop is not None and stop.is_set():
                break
            try:
                job = DueJob.model_validate(row)
                job_id = str(job.id)
                if previous and job_id <= previous:
                    raise ValueError("Invalid queue cursor.")
            except (ValidationError, ValueError):
                failures += 1
                continue
            cursor = max(cursor or job_id, job_id)
            token = str(uuid4())
            params = {"p_id": job_id, "p_token": token, "p_limit": settings.PICKUP_DISPATCH_MAX_ATTEMPTS}
            claimed = False
            try:
                parcel_id = await pickup_rpc("manage_pickup_dispatch", p_action="claim",
                                             p_ready_at=job.ready_at.isoformat(), **params)
                if parcel_id is None:
                    continue
                claimed = True
                parcel = UUID(parcel_id)
                lectures = await db.get_student_lectures(str(job.student_id))
                now = datetime.now(timezone.utc)
                due = notification_due_at(lectures, job.ready_at, now)
                if due is None or due > now:
                    await pickup_rpc("manage_pickup_dispatch", p_action="defer",
                                     p_due=(due or now + timedelta(hours=1)).isoformat(), **params)
                    continue
                otp = f"{randbelow(1_000_000):06d}"
                version = uuid4()
                await provider.prepare(job.id, otp)
                # The timetable guarantees this gap. PostgreSQL also fences the lease.
                finish = {
                    **params, "p_action": "finish", "p_digest": otp_digest(otp, parcel, job.student_id, version),
                    "p_version": str(version),
                    "p_due": (now + timedelta(minutes=settings.NOTIFICATION_MIN_FREE_MINUTES)).isoformat(),
                    "p_otp_minutes": settings.OTP_EXPIRY_MINUTES, "p_otp_attempts": settings.OTP_MAX_ATTEMPTS,
                }
                try:
                    receipt = await pickup_rpc("manage_pickup_dispatch", **finish)
                except DatabaseOperationError:
                    # An ambiguous commit is reconciled by replaying the same issuance version.
                    receipt = await pickup_rpc("manage_pickup_dispatch", **finish)
                if receipt == parcel_id:
                    dispatched += 1
                elif receipt is not None:
                    raise DatabaseOperationError("Invalid mock pickup receipt.")
            except Exception:
                failures += 1
                if claimed:
                    try:
                        retry_at = datetime.now(timezone.utc) + timedelta(seconds=settings.PICKUP_DISPATCH_RETRY_SECONDS)
                        await pickup_rpc("manage_pickup_dispatch", p_action="retry", p_due=retry_at.isoformat(), **params)
                    except DatabaseOperationError:
                        pass  # The lease expires and allows recovery.
        if cursor == previous:
            break
    return dispatched, failures


async def run_pickup_cycle(provider: PickupProvider, stop: asyncio.Event) -> tuple[int, int, int]:
    scheduled, failures = await schedule_pending_pickups(stop=stop)
    try:
        dispatched, dispatch_failures = await dispatch_due_pickups(provider, stop)
    except DatabaseOperationError:
        return scheduled, 0, failures + 1
    return scheduled, dispatched, failures + dispatch_failures


async def run_worker() -> None:
    if not settings.PICKUP_DISPATCH_ENABLED or settings.mock_auth_enabled:
        raise SystemExit("Pickup dispatch worker is disabled or lacks live database configuration.")
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    provider = MockWhatsApp()
    while not stop.is_set():
        scheduled, dispatched, failures = await run_pickup_cycle(provider, stop)
        print(f"Scheduled: {scheduled}. Mock receipts: {dispatched}. Failures: {failures}.", flush=True)
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.PICKUP_DISPATCH_INTERVAL_SECONDS)
        except TimeoutError:
            pass


def qr_digest(token: str, parcel: UUID, student: UUID, version: UUID, expires: int) -> str:
    return hash_otp(f"parcel-pickup-qr:v1:{parcel}:{student}:{version}:{expires}:{token}")


async def issue_student_credentials(parcel: UUID, student: UUID) -> dict | None:
    version = uuid4()
    expires = int(datetime.now(timezone.utc).timestamp()) + settings.OTP_EXPIRY_MINUTES * 60
    otp = f"{randbelow(1_000_000):06d}"
    token = f"ud1.{version.hex}.{token_urlsafe(32)}"
    status = await pickup_rpc(
        "issue_student_pickup_credentials", p_parcel=str(parcel), p_student=str(student),
        p_version=str(version), p_expires=expires,
        p_regen_seconds=settings.STUDENT_CREDENTIAL_REGEN_SECONDS,
        p_otp_hash=otp_digest(otp, parcel, student, version),
        p_qr_hash=qr_digest(token, parcel, student, version, expires),
    )
    if status in ("unavailable", "cooldown", "locked"):
        return {"status": status}
    if status != "issued":
        raise DatabaseOperationError("Invalid credential issuance response.")
    return {
        "status": "issued", "otp": otp, "qr_token": token,
        "expires_at": datetime.fromtimestamp(expires, timezone.utc).isoformat(),
    }


class QRCredential(BaseModel):
    qr_hash: str
    otp_version: UUID
    recipient_id: UUID
    expires: int


async def verify_pickup_qr(parcel: UUID, token: str, staff_id: str) -> str:
    raw = await pickup_rpc("read_pickup_qr", p_parcel=str(parcel))
    if raw is None:
        return "unavailable"
    try:
        credential = QRCredential.model_validate(raw)
    except ValidationError:
        raise DatabaseOperationError("Invalid QR verification response.") from None
    if not credential.qr_hash or token.split(".", 2)[1:2] != [credential.otp_version.hex]:
        return "unavailable"
    match = compare_digest(
        qr_digest(token, parcel, credential.recipient_id, credential.otp_version, credential.expires),
        credential.qr_hash,
    )
    result = await pickup_rpc(
        "complete_pickup_credential", p_parcel=str(parcel), p_staff=staff_id,
        p_version=str(credential.otp_version), p_match=match, p_cooldown=settings.OTP_COOLDOWN_SECONDS,
        p_method="qr",
    )
    if result not in ("collected", "invalid", "locked", "expired", "unavailable"):
        raise DatabaseOperationError("Invalid QR verification result.")
    return result


if __name__ == "__main__":
    asyncio.run(run_worker())
