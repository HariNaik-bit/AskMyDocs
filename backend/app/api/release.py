from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import func, select

from app.api.auth import CurrentUser, Db, protect_session_request
from app.models import ReleaseConsent
from app.services.release_admission import POLICY, enroll

router = APIRouter(prefix="/api/release", tags=["Release consent"])


class Declarations(BaseModel):
    invitation: str = Field(min_length=43, max_length=128, repr=False)
    consent: StrictBool
    adult: StrictBool
    india: StrictBool
    non_sensitive: StrictBool


@router.get("/consent")
def status(user: CurrentUser, db: Db):
    row = db.get(ReleaseConsent, user.id)
    return {"accepted": bool(row and row.policy_version == POLICY and row.revoked_at is None), "version": POLICY}


@router.post("/consent", dependencies=[Depends(protect_session_request)])
def accept(body: Declarations, request: Request, user: CurrentUser, db: Db):
    request.app.state.auth_limits.check((user.id, "consent"), 5)
    with db.no_autoflush:
        enroll(db, user, body, request.app.state.settings)
    db.commit()
    return {"accepted": True, "version": POLICY}


@router.delete("/consent", status_code=204, dependencies=[Depends(protect_session_request)])
def revoke(user: CurrentUser, db: Db):
    row = db.get(ReleaseConsent, user.id)
    if row:
        row.revoked_at = db.scalar(select(func.clock_timestamp()))
        db.commit()
