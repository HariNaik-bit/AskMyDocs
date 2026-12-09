from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.api.auth import CurrentUser, Db, limit_ai
from app.api.uploads import read_pdf_upload
from app.api.streaming import stream_bytes
from app.models import Document, Operation
from app.schemas.workspace import Answer, AskRequest, Citation, DocumentInfo, SearchRequest
from app.api.conversations import operation_metrics
from app.rag.gemini import GeminiBudgetExceeded, ProviderUnavailable
from app.services.library import document_info
from app.services.pdf import InvalidPDF, render_page
from app.services.workspace import DocumentLimit, DuplicateDocument, IndexUnavailable

router = APIRouter(prefix="/api/documents", tags=["Documents"])


@router.get("", response_model=list[DocumentInfo])
def list_documents(request: Request, user: CurrentUser, db: Db):
    query = request.app.state.library.documents(db, user.id)
    return [document_info(doc) for doc in db.scalars(query.order_by(Document.uploaded_at.desc()))]


@router.post("/upload", status_code=201, response_model=DocumentInfo,
             openapi_extra={"requestBody": {"required": True, "content": {
                 "application/pdf": {"schema": {"type": "string", "format": "binary"}},
             }}})
async def upload(request: Request, user: CurrentUser, db: Db,
                 filename: Annotated[str, Query(min_length=5, max_length=255)], upload_id: UUID | None = None):
    if request.app.state.settings.vercel_production:
        raise HTTPException(409, "Use the signed direct upload workflow for this demonstration.")
    slots = request.app.state.upload_slots
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "PDF processing is busy. Try again shortly.", headers={"Retry-After": "5"})
    try:
        name, data = await read_pdf_upload(request, filename)
        return await run_in_threadpool(request.app.state.library.upload, db, user.id, name, data, upload_id)
    except InvalidPDF as error:
        raise HTTPException(422, str(error)) from None
    except (DuplicateDocument, DocumentLimit) as error:
        raise HTTPException(409, str(error)) from None
    except IndexUnavailable as error:
        raise HTTPException(503, str(error)) from None
    except OSError:
        raise HTTPException(503, "PDF storage is temporarily unavailable.") from None
    finally:
        slots.release()


@router.get("/uploads/{upload_id}")
def upload_status(upload_id: UUID, request: Request, user: CurrentUser):
    try:
        return {"stage": request.app.state.library.stage(user.id, upload_id)}
    except KeyError:
        raise HTTPException(404, "No active upload found.") from None


@router.post("/search", response_model=list[Citation])
def search(body: SearchRequest, request: Request, user: CurrentUser, db: Db):
    library = request.app.state.library
    try:
        documents = library.load_indexes(db, user.id, body.document_ids)
        db.commit()
        return [Citation(document_id=doc.id, document_name=doc.name, page=chunk.page, excerpt=chunk.text)
                for doc, chunk in library.rag.search(body.query, documents)]
    except KeyError:
        raise HTTPException(404, "Document not found.") from None
    except (OSError, IndexUnavailable):
        raise HTTPException(503, "Document search is temporarily unavailable.") from None


def run_tool(body, request, user, db, tool, ids=None):
    library = request.app.state.library
    owner = user.id
    if tool in {"summary", "comparison"}:
        limit_ai(request, owner)
    try:
        documents = library.load_indexes(db, owner, ids if ids is not None else body.document_ids)
        db.commit()
        result = library.rag.answer_for_documents(body.model_copy(update={"tool": tool, "previous_questions": []}),
                                                  documents)
    except KeyError:
        raise HTTPException(404, "A selected document was not found.") from None
    except GeminiBudgetExceeded as error:
        raise HTTPException(429, str(error), headers={"Retry-After": str(error.retry_after)}) from None
    except (ProviderUnavailable, IndexUnavailable) as error:
        raise HTTPException(503, str(error)) from None
    except OSError:
        raise HTTPException(503, "Document storage is temporarily unavailable.") from None
    db.add(Operation(owner_id=owner, tool=tool, metrics=operation_metrics(result)))
    db.commit()
    return result


@router.post("/compare", response_model=Answer)
def compare(body: AskRequest, request: Request, user: CurrentUser, db: Db):
    return run_tool(body, request, user, db, "comparison")


@router.post("/questions", response_model=Answer)
def questions(body: AskRequest, request: Request, user: CurrentUser, db: Db):
    return run_tool(body, request, user, db, "questions")


@router.post("/keywords", response_model=Answer)
def keywords(body: AskRequest, request: Request, user: CurrentUser, db: Db):
    return run_tool(body, request, user, db, "keywords")


@router.post("/{document_id}/summarize", response_model=Answer)
def summarize(document_id: UUID, body: AskRequest, request: Request, user: CurrentUser, db: Db):
    return run_tool(body, request, user, db, "summary", ids=[document_id])


def owned_document(request, db, user, document_id):
    try:
        return request.app.state.library.get(db, user.id, document_id)
    except KeyError:
        raise HTTPException(404, "Document not found.") from None


@router.get("/{document_id}", response_model=DocumentInfo)
def document(document_id: UUID, request: Request, user: CurrentUser, db: Db):
    return document_info(owned_document(request, db, user, document_id))


@router.get("/{document_id}/status")
def status(document_id: UUID, request: Request, user: CurrentUser, db: Db):
    doc = owned_document(request, db, user, document_id)
    return {"stage": doc.status, **({"ocr_pages": doc.ocr_pages} if doc.ocr_pages else {})}


@router.post("/{document_id}/reindex", response_model=DocumentInfo)
def reindex(document_id: UUID, request: Request, user: CurrentUser, db: Db):
    library = request.app.state.library
    try:
        doc = library.get(db, user.id, document_id, lock=True)
        result = library._upgrade_extraction(db, doc)
        if result is None:
            raise HTTPException(422, "No usable text could be recovered. The existing index was retained.")
        db.commit()
        return result.info
    except KeyError:
        raise HTTPException(404, "Document not found.") from None
    except (IndexUnavailable, OSError):
        raise HTTPException(503, "Re-indexing is temporarily unavailable.") from None


@router.get("/{document_id}/pages/{page}", response_class=Response,
            responses={200: {"content": {"image/png": {}}}})
def page_preview(document_id: UUID, page: Annotated[int, Path(ge=1)], request: Request,
                 user: CurrentUser, db: Db):
    return preview_image(document_id, page, request, user, db)


@router.get("/{document_id}/preview", response_class=Response,
            responses={200: {"content": {"image/png": {}}}})
def preview(document_id: UUID, request: Request, user: CurrentUser, db: Db,
            page: Annotated[int, Query(ge=1)] = 1):
    return preview_image(document_id, page, request, user, db)


def preview_image(document_id, page, request, user, db):
    doc = owned_document(request, db, user, document_id)
    if page > doc.page_count:
        raise HTTPException(404, "Page not found.")
    try:
        pdf = request.app.state.library.read_pdf(doc)
        image = render_page(pdf, page)
    except FileNotFoundError:
        raise HTTPException(404, "The PDF file is unavailable.") from None
    except OSError:
        raise HTTPException(503, "PDF storage is temporarily unavailable.") from None
    except (ValueError, RuntimeError):
        raise HTTPException(422, "This PDF page could not be rendered.") from None
    return stream_bytes(image, "image/png", {"Cache-Control": "no-store"})


@router.delete("/{document_id}", status_code=204)
def delete(document_id: UUID, request: Request, user: CurrentUser, db: Db):
    try:
        request.app.state.library.delete(db, user.id, document_id)
    except KeyError:
        raise HTTPException(404, "Document not found.") from None
