from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from logging import getLogger
from threading import BoundedSemaphore, Lock
from time import perf_counter
from uuid import UUID, uuid4

import faiss
import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError

from app.models import Document, DocumentChunk, PendingPDFCleanup, User, utcnow
from app.rag.index import Chunk, VectorIndex, split_structured_pages
from app.schemas.workspace import DocumentInfo
from app.services.document_info import document_info
from app.services.layout import EXTRACTION_VERSION, extract_structured_pages
from app.services.pdf import InvalidPDF
from app.services.pdf_cleanup import RETRY_INTERVAL, cleanup_ready_pdfs, remote_pdf_storage
from app.services.storage import LocalStorage
from app.services.workspace import DocumentLimit, DuplicateDocument, IndexUnavailable

logger = getLogger(__name__)


@dataclass(frozen=True)
class IndexedDocument:
    info: DocumentInfo
    index: VectorIndex


class Library:
    def __init__(self, settings, rag, *, storage_transport=None):
        self.settings = settings
        self.rag = rag
        self.pdfs = LocalStorage(settings.pdf_storage_path, ".pdf")
        self.remote_pdfs = remote_pdf_storage(settings, transport=storage_transport)
        self.indexes = LocalStorage(settings.faiss_storage_path, ".faiss") if settings.faiss_cache_enabled else None
        self.active = {}
        self.status_lock = Lock()
        self.pdf_cache = OrderedDict()
        self.pdf_cache_lock = Lock()
        self.pdf_cache_bytes = 0
        self.processing_slots = BoundedSemaphore(settings.concurrent_uploads)

    def close(self):
        if self.remote_pdfs is not None:
            self.remote_pdfs.close()

    def read_pdf(self, doc):
        if doc.storage_backend == "local":
            return self.pdfs.read(doc.owner_id, doc.storage_id)
        if self.remote_pdfs is None or self.remote_pdfs.scope != doc.storage_scope:
            raise OSError("The configured private bucket does not match this document.")
        key = (doc.owner_id, doc.storage_id, doc.content_hash)
        if self.settings.hosted:
            with self.pdf_cache_lock:
                cached = self.pdf_cache.get(key)
                if cached is not None:
                    self.pdf_cache.move_to_end(key)
                    return cached
        content = self.remote_pdfs.read(doc.owner_id, doc.storage_id)
        if len(content) != doc.size or sha256(content).hexdigest() != doc.content_hash:
            raise OSError("Stored PDF content did not match the uploaded document.")
        if self.settings.hosted:
            with self.pdf_cache_lock:
                old = self.pdf_cache.pop(key, b"")
                self.pdf_cache_bytes -= len(old)
                self.pdf_cache[key] = content
                self.pdf_cache_bytes += len(content)
                while self.pdf_cache_bytes > 20 * 1024**2 or len(self.pdf_cache) > 16:
                    _, removed = self.pdf_cache.popitem(last=False)
                    self.pdf_cache_bytes -= len(removed)
        return content

    def _cache_index(self, owner, storage_id, payload):
        if self.indexes is not None:
            self.indexes.write(owner, storage_id, payload)

    def stage(self, owner, upload_id):
        with self.status_lock:
            return self.active[(owner, upload_id)]

    def _stage(self, key, stage):
        with self.status_lock:
            self.active[key] = stage

    def documents(self, db, owner):
        return select(Document).where(Document.owner_id == owner)

    def get(self, db, owner, document_id, *, lock=False):
        query = self.documents(db, owner).where(Document.id == document_id)
        doc = db.scalar(query.with_for_update() if lock else query)
        if doc is None:
            raise KeyError(document_id)
        return doc

    def _check_constraints(self, db, owner, digest):
        if self.settings.vercel_production:
            from app.services.release_admission import require_approved_pdf
            require_approved_pdf(db, digest)
        if db.scalar(select(Document.id).where(Document.owner_id == owner, Document.content_hash == digest)):
            raise DuplicateDocument("This PDF is already in your library.")
        if db.scalar(select(func.count()).select_from(Document).where(Document.owner_id == owner)) >= self.settings.max_documents:
            raise DocumentLimit("The workspace document limit has been reached.")

    def upload(self, db, owner, name, content, upload_id, *, document_id=None, on_stage=None, on_commit=None):
        def progress(stage):
            self._stage(key, stage)
            if on_stage is not None:
                on_stage(stage)
        key = (owner, upload_id or uuid4())
        with self.status_lock:
            if key in self.active:
                raise DuplicateDocument("This upload is already being processed.")
            self.active[key] = "queued"
        storage_id = uuid4()
        writing = False
        remote = self.remote_pdfs if self.settings.pdf_storage_backend == "supabase" else None
        started = perf_counter()
        try:
            digest = sha256(content).hexdigest()
            self._check_constraints(db, owner, digest)
            db.rollback()
            progress("extracting")
            ocr_pages = []
            pages = extract_structured_pages(content, self.settings.max_pdf_pages, ocr_settings=self.settings,
                                             ocr_report=ocr_pages, on_ocr=lambda: progress("ocr"))
            chunks = split_structured_pages(pages, self.settings.chunk_size, self.settings.chunk_overlap)
            if not chunks:
                codes = ", ".join(sorted({page["status"] for page in ocr_pages}))
                message = "This PDF has no extractable text. Scanned PDFs require OCR."
                raise InvalidPDF(f"{message} OCR status: {codes}." if codes else message)
            progress("embedding")
            vectors = np.asarray(self.rag._embed([chunk.text for chunk in chunks]), dtype="<f4")
            progress("indexing")
            index = faiss.serialize_index(VectorIndex(chunks, vectors).index).tobytes()
            pending = None
            if remote is not None:
                # Commit the reservation before sending bytes. The row lock prevents
                # a cleanup worker from deleting an object while its upload commits.
                db.add(PendingPDFCleanup(storage_id=storage_id, owner_id=owner, storage_scope=remote.scope,
                                         available_at=utcnow() + RETRY_INTERVAL))
                db.commit()
                pending = db.get(PendingPDFCleanup, storage_id, with_for_update=True)
                if pending is None:
                    raise OSError("The upload reservation expired. Try the upload again.")
            db.scalar(select(User.id).where(User.id == owner).with_for_update())
            self._check_constraints(db, owner, digest)
            document_id = document_id or uuid4()
            doc = Document(id=document_id, owner_id=owner, original_name=name, storage_id=storage_id,
                           storage_backend="supabase" if remote is not None else "local",
                           storage_scope=remote.scope if remote is not None else None,
                           size=len(content), page_count=len(pages), content_hash=digest, chunk_count=len(chunks),
                           embedding_model=self.settings.embedding_model, chunk_size=self.settings.chunk_size,
                           chunk_overlap=self.settings.chunk_overlap, index_hash=sha256(index).hexdigest(),
                           extraction_version=EXTRACTION_VERSION, ocr_pages=ocr_pages)
            db.add(doc)
            db.flush()
            db.add_all(DocumentChunk(document_id=document_id, page=chunk.page, text=chunk.text,
                                    position=position, vector=vector.tobytes())
                       for position, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)))
            db.flush()
            if on_commit is not None:
                on_commit(db)
            writing = True
            (remote if remote is not None else self.pdfs).write(owner, storage_id, content)
            self._cache_index(owner, storage_id, index)
            if pending is not None:
                db.delete(pending)
            db.commit()
            writing = False
            logger.info("PDF indexed in %.2fs (%d pages, %d chunks)", perf_counter() - started,
                        len(pages), len(chunks))
            return document_info(doc)
        except Exception:
            db.rollback()
            if writing:
                if remote is None:
                    self._remove_local_file(self.pdfs, owner, storage_id)
                self._remove_local_file(self.indexes, owner, storage_id)
            raise
        finally:
            with self.status_lock:
                self.active.pop(key, None)

    @staticmethod
    def _remove_local_file(storage, owner, storage_id):
        if storage is not None:
            try:
                storage.delete(owner, storage_id)
            except OSError:
                logger.warning("An AskMyDocs storage file could not be removed.")

    def delete(self, db, owner, document_id):
        doc = self.get(db, owner, document_id, lock=True)
        storage_id = doc.storage_id
        scope = doc.storage_scope
        if scope is not None:
            db.add(PendingPDFCleanup(storage_id=storage_id, owner_id=owner, storage_scope=scope, available_at=utcnow()))
        db.delete(doc)
        db.commit()
        self._remove_local_file(self.indexes, owner, storage_id)
        if scope is None:
            self._remove_local_file(self.pdfs, owner, storage_id)
        elif self.remote_pdfs is not None and self.remote_pdfs.scope == scope:
            try:
                cleanup_ready_pdfs(db, self.remote_pdfs, storage_id=storage_id)
            except SQLAlchemyError:
                db.rollback()
                logger.warning("The committed private PDF deletion remains queued for cleanup.")

    def load_indexes(self, db, owner, document_ids=None):
        query = self.documents(db, owner)
        wanted = set(document_ids) if document_ids is not None else None
        if wanted is not None:
            query = query.where(Document.id.in_(wanted))
        docs = db.scalars(query.order_by(Document.id).with_for_update()).all()
        if wanted is not None and {doc.id for doc in docs} != wanted:
            raise KeyError("Document not found.")
        if self.settings.vercel_production:
            from app.services.release_admission import require_approved_pdf
            for doc in docs:
                require_approved_pdf(db, doc.content_hash)
        return [self._load_index(db, doc) for doc in docs]

    def _load_index(self, db, doc):
        if doc.extraction_version < EXTRACTION_VERSION:
            upgraded = self._upgrade_extraction(db, doc, defer_if_busy=True)
            if upgraded is not None:
                return upgraded
        rows = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
                          .order_by(DocumentChunk.position)).all()
        chunks = [Chunk(row.page, row.text) for row in rows]
        if doc.embedding_model == self.settings.embedding_model:
            if self.indexes is not None:
                try:
                    payload = self.indexes.read(doc.owner_id, doc.storage_id)
                    if sha256(payload).hexdigest() == doc.index_hash:
                        index = faiss.deserialize_index(np.frombuffer(payload, dtype=np.uint8))
                        if index.ntotal == len(chunks) and index.d * 4 == len(rows[0].vector):
                            return IndexedDocument(document_info(doc), VectorIndex.from_index(chunks, index))
                except (OSError, RuntimeError):
                    pass
            vectors = np.stack([np.frombuffer(row.vector, dtype="<f4") for row in rows])
            if self.indexes is None:
                return IndexedDocument(document_info(doc), VectorIndex(chunks, vectors))
        else:
            vectors = np.asarray(self.rag._embed([chunk.text for chunk in chunks]), dtype="<f4")
            for row, vector in zip(rows, vectors, strict=True):
                row.vector = vector.tobytes()
            doc.embedding_model = self.settings.embedding_model
        rebuilt = VectorIndex(chunks, vectors)
        payload = faiss.serialize_index(rebuilt.index).tobytes()
        self._cache_index(doc.owner_id, doc.storage_id, payload)
        doc.index_hash = sha256(payload).hexdigest()
        return IndexedDocument(document_info(doc), rebuilt)

    def _upgrade_extraction(self, db, doc, *, defer_if_busy=False):
        if not self.processing_slots.acquire(blocking=False):
            if defer_if_busy:
                return None
            raise IndexUnavailable("PDF processing is busy. Try again shortly.")
        try:
            return self._rebuild_extraction(db, doc)
        finally:
            self.processing_slots.release()

    def _rebuild_extraction(self, db, doc):
        # The caller owns the row lock. A failed transaction keeps the old chunk snapshot;
        # a mismatched file digest is rebuilt from that committed snapshot on the next read.
        try:
            pdf = self.read_pdf(doc)
            ocr_pages = []
            pages = extract_structured_pages(pdf, max(doc.page_count, self.settings.max_pdf_pages),
                                             ocr_settings=self.settings, ocr_report=ocr_pages)
        except (FileNotFoundError, InvalidPDF):
            return None
        chunks = split_structured_pages(pages, self.settings.chunk_size, self.settings.chunk_overlap)
        if not chunks:
            return None
        vectors = np.asarray(self.rag._embed([chunk.text for chunk in chunks]), dtype="<f4")
        index = VectorIndex(chunks, vectors)
        payload = faiss.serialize_index(index.index).tobytes()
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
        db.add_all(DocumentChunk(document_id=doc.id, page=chunk.page, text=chunk.text,
                                 position=position, vector=vector.tobytes())
                   for position, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)))
        doc.chunk_count = len(chunks)
        doc.chunk_size = self.settings.chunk_size
        doc.chunk_overlap = self.settings.chunk_overlap
        doc.embedding_model = self.settings.embedding_model
        doc.extraction_version = EXTRACTION_VERSION
        doc.ocr_pages = ocr_pages
        doc.index_hash = sha256(payload).hexdigest()
        db.flush()
        self._cache_index(doc.owner_id, doc.storage_id, payload)
        return IndexedDocument(document_info(doc), index)
