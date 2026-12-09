"""Opt-in direct uploads for the restricted Vercel preview."""
from datetime import timedelta
from hashlib import sha256
from hmac import compare_digest
import os
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from app.api.auth import CurrentUser, Db
from app.models import PendingPDFCleanup, PreviewUpload, PreviewUsageEvent, utcnow
from app.services.document_info import document_info
from app.services.pdf import InvalidPDF
from app.services.pdf_cleanup import cleanup_ready_pdfs
from app.services.workspace_errors import DocumentLimit, DuplicateDocument, IndexUnavailable

router = APIRouter(prefix="/api/documents/uploads", tags=["Direct PDF upload"])
TICKET_LIFETIME = timedelta(minutes=30)
# Supabase upload tokens can remain valid for two hours. Retain the cleanup
# record past expiry so deleting a staging object cannot enable token reuse.
STAGING_RETENTION = timedelta(hours=2, minutes=45)
LEASE = timedelta(minutes=6)


class UploadRequest(BaseModel):
    filename: str = Field(min_length=5, max_length=255)
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def owned_ticket(db, owner, ticket_id, *, lock=False):
    query = select(PreviewUpload).where(PreviewUpload.id == ticket_id, PreviewUpload.owner_id == owner)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    ticket = db.scalar(query)
    if ticket is None:
        raise HTTPException(404, "Upload not found.")
    return ticket


def lease_condition(ticket_id, token):
    return (PreviewUpload.id == ticket_id, PreviewUpload.lease_token == token)


def settle_ticket(factory, ticket_id, token, stage):
    with factory.begin() as db:
        db.execute(update(PreviewUpload).where(*lease_condition(ticket_id, token))
                   .values(stage=stage, lease_token=None, lease_until=None))


@router.post("/tickets", status_code=201)
def issue_ticket(body: UploadRequest, request: Request, user: CurrentUser, db: Db):
    library = request.app.state.library
    remote = library.remote_pdfs
    if body.size > remote.max_bytes:
        raise HTTPException(413, "PDF exceeds the configured upload limit.")
    name = body.filename
    if not name.lower().endswith(".pdf") or any(ord(c) < 32 or c in "/\\" for c in name):
        raise HTTPException(422, "Provide a valid PDF filename.")
    request.app.state.auth_limits.check((user.id, "upload-ticket"), 4)
    owner = user.id
    if request.app.state.settings.vercel_production:
        from app.services.release_admission import require_approved_pdf
        require_approved_pdf(db, body.sha256)
    try:
        cleanup_ready_pdfs(db, remote, limit=2)
    except OSError:
        db.rollback()
    if request.app.state.settings.vercel_production:
        from app.services.release_storage import reserve_capacity
        reserve_capacity(db, request.app.state.settings)
    now = utcnow()
    ticket = PreviewUpload(id=uuid4(), owner_id=owner, staging_id=uuid4(), filename=name,
                           size=body.size, digest=body.sha256, stage="waiting", expires_at=now + TICKET_LIFETIME)
    db.add(ticket)
    db.add(PendingPDFCleanup(storage_id=ticket.staging_id, owner_id=owner, storage_scope=remote.scope,
                             available_at=now + STAGING_RETENTION))
    db.commit()
    try:
        capability = remote.sign_upload(owner, ticket.staging_id)
    except OSError:
        raise HTTPException(503, "Could not prepare private upload.") from None
    return {"id": ticket.id, "upload_url": capability, "expires_at": ticket.expires_at}


@router.get("/tickets/{ticket_id}")
def ticket_status(ticket_id: UUID, user: CurrentUser, db: Db):
    ticket = owned_ticket(db, user.id, ticket_id)
    return {"stage": ticket.stage}


@router.post("/tickets/{ticket_id}/finalize", status_code=201)
def finalize_ticket(ticket_id: UUID, request: Request, user: CurrentUser, db: Db, response: Response):
    library = request.app.state.library
    factory = request.app.state.db
    owner = user.id
    ticket = owned_ticket(db, owner, ticket_id, lock=True)
    if ticket.stage == "complete":
        try:
            response.status_code = 200
            return document_info(library.get(db, owner, ticket_id))
        except KeyError:
            raise HTTPException(410, "The finalized document was deleted.") from None
    now = utcnow()
    if ticket.stage == "rejected" or ticket.expires_at <= now:
        raise HTTPException(410, "This upload ticket is closed.")
    if ticket.lease_until is not None and ticket.lease_until > now:
        response.status_code = 202
        return {"stage": ticket.stage}
    slots = request.app.state.upload_slots
    if not slots.acquire(blocking=False):
        response.status_code = 202
        return {"stage": "queued"}
    try:
        token = uuid4()
        ticket.lease_token = token
        ticket.lease_until = now + LEASE
        ticket.stage = "extracting"
        staging_id, name, size, digest = ticket.staging_id, ticket.filename, ticket.size, ticket.digest
        db.commit()

        def progress(stage):
            with factory.begin() as progress_db:
                progress_db.execute(update(PreviewUpload).where(*lease_condition(ticket_id, token))
                                    .values(stage=stage))

        def mark_complete(session):
            current = owned_ticket(session, owner, ticket_id, lock=True)
            if current.lease_token != token or current.lease_until <= utcnow():
                raise IndexUnavailable("The upload lease expired. Try finalizing again.")
            current.stage = "complete"
            current.lease_token = current.lease_until = None

        try:
            data = library.remote_pdfs.read(owner, staging_id)
            if len(data) != size or sha256(data).hexdigest() != digest:
                raise InvalidPDF("The uploaded PDF did not match its declared size or checksum.")
            # Use the already validated bytes. The normal library writer creates
            # the canonical object at a new key and records its cleanup on failure.
            return library.upload(db, owner, name, data, ticket_id, document_id=ticket_id,
                                  on_stage=progress, on_commit=mark_complete)
        except (DuplicateDocument, DocumentLimit, InvalidPDF) as error:
            db.rollback()
            settle_ticket(factory, ticket_id, token, "rejected")
            raise HTTPException(422 if isinstance(error, InvalidPDF) else 409, str(error)) from None
        except (OSError, IndexUnavailable):
            db.rollback()
            settle_ticket(factory, ticket_id, token, "waiting")
            raise HTTPException(503, "The upload could not be finalized. Retry using the same ticket.") from None
    finally:
        slots.release()


@router.get("/cleanup")
def cleanup_preview(request: Request):
    secret = os.environ.get("CRON_SECRET", "")
    provided = request.headers.get("authorization", "").encode()
    if not secret or not compare_digest(provided, f"Bearer {secret}".encode()):
        raise HTTPException(403, "Cleanup authorization required.")
    factory = request.app.state.db
    storage = request.app.state.library.remote_pdfs
    now = utcnow()
    with factory() as db:
        settled, retrying = cleanup_ready_pdfs(db, storage, limit=5)
        db.execute(delete(PreviewUpload).where(PreviewUpload.expires_at < now - timedelta(days=2),
                                              (PreviewUpload.lease_until.is_(None)) | (PreviewUpload.lease_until < now)))
        db.execute(delete(PreviewUsageEvent).where(PreviewUsageEvent.seen_at < now - timedelta(days=32)))
        db.commit()
    return {"settled": settled, "retrying": retrying}
