"""Invitation admission and consent are committed together under a PostgreSQL lock."""
from datetime import timedelta
from hashlib import sha256
import re

from fastapi import HTTPException
from sqlalchemy import func, select

from app.models import ReleaseConsent, ReleaseInvitation, User

POLICY = "india-adult-demo-2026-12-09"
ADMISSION_LOCK = 0x41534B41444D


def digest(value):
    return sha256(value.encode()).hexdigest()


def enroll(db, user, body, settings):
    if not all(getattr(body, name, False) is True for name in ("consent", "adult", "india", "non_sensitive")):
        raise HTTPException(403, "Accept the adult eligibility, India access and document privacy declarations.")
    token = body.invitation or ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token):
        raise HTTPException(403, "A current invitation for this account is required.")
    db.execute(select(func.pg_advisory_xact_lock(ADMISSION_LOCK)))
    now = db.scalar(select(func.clock_timestamp()))
    invitation = db.get(ReleaseInvitation, digest(token))
    if (invitation is None or invitation.email_digest != digest(user.email.lower())
            or invitation.expires_at <= now or invitation.used_at is not None
            or invitation.reviewed_at is None):
        raise HTTPException(403, "A current invitation for this account is required.")
    new = user.id is None
    count = db.scalar(select(func.count()).select_from(User))
    if count + int(new) > settings.release_max_users:
        raise HTTPException(429, "The demonstration enrollment limit has been reached.")
    recent = db.scalar(select(func.count()).select_from(ReleaseConsent).where(
        ReleaseConsent.accepted_at > now - timedelta(days=1)))
    if recent >= settings.release_signups_per_day:
        raise HTTPException(429, "Daily enrollment is full. Try again tomorrow.", headers={"Retry-After": "86400"})
    db.flush()
    consent = db.get(ReleaseConsent, user.id)
    if consent is None:
        consent = ReleaseConsent(user_id=user.id)
        db.add(consent)
    consent.policy_version = POLICY
    consent.accepted_at = now
    consent.revoked_at = None
    invitation.used_at = now
    invitation.user_id = user.id


def require_admission(db, owner):
    consent = db.get(ReleaseConsent, owner)
    if consent is None or consent.revoked_at is not None or consent.policy_version != POLICY:
        raise HTTPException(403, "Accept the current release consent with an operator-reviewed invitation.")


def require_approved_pdf(db, content_hash):
    from app.models import ReleaseDocumentApproval
    if db.get(ReleaseDocumentApproval, content_hash) is None:
        raise HTTPException(403, "Use an operator-reviewed nonsensitive demonstration PDF.")
