from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.api.uploads import read_pdf_upload
from app.rag.gemini import ProviderUnavailable
from app.schemas.workspace import Answer, AskRequest, DocumentInfo
from app.services.pdf import InvalidPDF, render_page
from app.services.workspace import DocumentLimit, DuplicateDocument, IndexUnavailable

router = APIRouter(prefix="/api")


@router.get("/documents", response_model=list[DocumentInfo])
def documents(request: Request):
    return request.app.state.workspace.list()


@router.post(
    "/documents/upload", status_code=201, response_model=DocumentInfo,
    openapi_extra={"requestBody": {"required": True, "content": {
        "application/pdf": {"schema": {"type": "string", "format": "binary"}},
    }}},
)
async def upload(request: Request, filename: Annotated[str, Query(min_length=5, max_length=255)],
                 upload_id: UUID | None = None):
    name, data = await read_pdf_upload(request, filename)
    try:
        return await run_in_threadpool(request.app.state.workspace.upload, name, data, upload_id)
    except InvalidPDF as error:
        raise HTTPException(422, str(error)) from error
    except (DuplicateDocument, DocumentLimit) as error:
        raise HTTPException(409, str(error)) from error
    except IndexUnavailable as error:
        raise HTTPException(503, str(error)) from error


@router.get("/documents/uploads/{upload_id}")
def upload_status(upload_id: UUID, request: Request):
    try:
        stage = request.app.state.workspace.upload_status(upload_id)
    except KeyError as error:
        raise HTTPException(404, "No active upload found.") from error
    return {"stage": stage}


def get_document(request: Request, document_id: UUID):
    try:
        return request.app.state.workspace.get(document_id)
    except KeyError as error:
        raise HTTPException(404, "Document not found.") from error


@router.get("/documents/{document_id}", response_model=DocumentInfo)
def document(document_id: UUID, request: Request):
    return get_document(request, document_id).info


@router.get("/documents/{document_id}/pages/{page}", response_class=Response,
            responses={200: {"content": {"image/png": {}}}})
def preview(document_id: UUID, page: Annotated[int, Path(ge=1)], request: Request):
    doc = get_document(request, document_id)
    if page > doc.info.page_count:
        raise HTTPException(404, "Page not found.")
    try:
        image = render_page(doc.content, page)
    except (ValueError, RuntimeError) as error:
        raise HTTPException(422, "This PDF page could not be rendered.") from error
    return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.delete("/documents/{document_id}", status_code=204)
def delete(document_id: UUID, request: Request):
    try:
        request.app.state.workspace.delete(document_id)
    except KeyError as error:
        raise HTTPException(404, "Document not found.") from error


@router.post("/chat/ask", response_model=Answer)
def ask(body: AskRequest, request: Request):
    try:
        return request.app.state.workspace.ask(body)
    except KeyError as error:
        raise HTTPException(404, "A selected document was not found.") from error
    except (ProviderUnavailable, IndexUnavailable) as error:
        raise HTTPException(503, str(error)) from error
