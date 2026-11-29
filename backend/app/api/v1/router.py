"""API v1 Route Aggregator."""

from fastapi import APIRouter
from app.api.health import router as health_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.ocr import router as ocr_router
from app.api.v1.endpoints.parcels import router as parcels_router

from app.api.v1.endpoints.timetable import router as timetable_router

from app.api.v1.endpoints.pickup import router as pickup_router

from app.api.v1.endpoints.hostel import router as hostel_router

from app.api.v1.endpoints.analytics import router as analytics_router

from app.api.v1.endpoints.expected_parcels import router as expected_parcel_router

from app.api.v1.endpoints.cod import router as cod_router

api_v1_router = APIRouter()
api_v1_router.include_router(cod_router, prefix="/payments", tags=["Payment coordination"])
api_v1_router.include_router(expected_parcel_router, prefix="/expected-parcels", tags=["Expected parcels"])
api_v1_router.include_router(analytics_router, prefix='/admin', tags=['Admin analytics'])
api_v1_router.include_router(hostel_router, prefix='/hostel', tags=['Hostel logistics'])
api_v1_router.include_router(pickup_router, tags=["Pickup and notifications"])

# Register health check under v1 as well as root API prefix
api_v1_router.include_router(health_router, prefix="", tags=["Health"])

# Authentication & Authorization Endpoints
api_v1_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])

# OCR & Scanning Endpoints (Phase 3E)
api_v1_router.include_router(ocr_router, prefix="/ocr", tags=["OCR & Scanning"])

# Parcel Registration Endpoints (Phase 3G)
api_v1_router.include_router(parcels_router, prefix="/parcels", tags=["Parcels"])

api_v1_router.include_router(timetable_router, prefix="/students", tags=["Timetables"])

# Future phase routers will be cleanly mounted here:
# api_v1_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
# api_v1_router.include_router(ocr_router, prefix="/ocr", tags=["OCR"])
# api_v1_router.include_router(parcels_router, prefix="/parcels", tags=["Parcels"])
# api_v1_router.include_router(students_router, prefix="/students", tags=["Students"])
# api_v1_router.include_router(notifications_router, prefix="/notifications", tags=["Notifications"])
# api_v1_router.include_router(verification_router, prefix="/verification", tags=["Verification"])
# api_v1_router.include_router(hostel_router, prefix="/hostel", tags=["Hostel Logistics"])
# api_v1_router.include_router(analytics_router, prefix="/analytics", tags=["Analytics"])
