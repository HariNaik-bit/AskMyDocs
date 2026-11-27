from dataclasses import dataclass
from hashlib import sha256
from logging import getLogger
from threading import Lock
from time import perf_counter
from uuid import UUID, uuid4

from app.rag.index import VectorIndex, split_pages
from app.schemas.workspace import Answer, AskRequest, DocumentInfo
from app.services.pdf import InvalidPDF, extract_pages
from app.services.workspace import DocumentLimit, DuplicateDocument, INSUFFICIENT, RagEngine

logger = getLogger(__name__)


@dataclass(frozen=True)
class StoredDocument:
    info: DocumentInfo
    content: bytes
    digest: str
    index: VectorIndex


class Workspace(RagEngine):
    def __init__(self, settings, generator, encoder=None):
        super().__init__(settings, generator, encoder)
        self.documents: dict[UUID, StoredDocument] = {}
        self.lock = Lock()
        self.upload_lock = Lock()
        self.upload_stages: dict[UUID, str] = {}

    def upload_status(self, upload_id: UUID) -> str:
        with self.lock:
            return self.upload_stages[upload_id]

    def upload(self, name: str, content: bytes, upload_id: UUID | None = None) -> DocumentInfo:
        upload_id = upload_id or uuid4()
        with self.lock:
            if upload_id in self.upload_stages:
                raise DuplicateDocument("This upload is already being processed.")
            self.upload_stages[upload_id] = "queued"
        started = perf_counter()
        try:
            info = self._index_document(name, content, upload_id)
            logger.info("PDF indexed in %.2fs (%d pages, %d chunks)", perf_counter() - started,
                        info.page_count, info.chunk_count)
            return info
        finally:
            with self.lock:
                del self.upload_stages[upload_id]

    def _set_upload_stage(self, upload_id: UUID, stage: str):
        with self.lock:
            self.upload_stages[upload_id] = stage

    def _index_document(self, name: str, content: bytes, upload_id: UUID) -> DocumentInfo:
        digest = sha256(content).hexdigest()
        with self.upload_lock:
            with self.lock:
                if any(doc.digest == digest for doc in self.documents.values()):
                    raise DuplicateDocument("This PDF is already in the workspace.")
                if len(self.documents) >= self.settings.max_documents:
                    raise DocumentLimit("The workspace document limit has been reached.")
            self._set_upload_stage(upload_id, "extracting")
            pages = extract_pages(content, self.settings.max_pdf_pages)
            chunks = split_pages(pages, self.settings.chunk_size, self.settings.chunk_overlap)
            if not chunks:
                raise InvalidPDF("This PDF has no extractable text. Scanned PDFs require OCR.")
            info = DocumentInfo(id=uuid4(), name=name, size=len(content), page_count=len(pages), chunk_count=len(chunks))
            self._set_upload_stage(upload_id, "embedding")
            vectors = self._embed([chunk.text for chunk in chunks])
            self._set_upload_stage(upload_id, "indexing")
            index = VectorIndex(chunks, vectors)
            with self.lock:
                self.documents[info.id] = StoredDocument(info, content, digest, index)
            return info

    def list(self) -> list[DocumentInfo]:
        with self.lock:
            return [doc.info for doc in self.documents.values()]

    def get(self, document_id: UUID) -> StoredDocument:
        with self.lock:
            return self.documents[document_id]

    def delete(self, document_id: UUID):
        with self.lock:
            del self.documents[document_id]

    def ask(self, request: AskRequest) -> Answer:
        with self.lock:
            documents = (list(self.documents.values()) if request.document_ids is None
                         else [self.documents[key] for key in dict.fromkeys(request.document_ids)])
        answer = self.answer_for_documents(request, documents)
        with self.lock:
            if any(citation.document_id not in self.documents for citation in answer.citations):
                answer.answer = INSUFFICIENT
                answer.citations = []
        return answer
