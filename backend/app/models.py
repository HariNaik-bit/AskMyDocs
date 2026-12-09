from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON, BigInteger, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("owner_id", "content_hash", name="uq_document_owner_hash"),
        CheckConstraint("size > 0 AND page_count > 0 AND chunk_count > 0", name="ck_document_counts"),
        CheckConstraint("chunk_size > chunk_overlap AND chunk_overlap >= 0", name="ck_document_chunk_config"),
        CheckConstraint("(storage_backend = 'local' AND storage_scope IS NULL) OR "
                        "(storage_backend = 'supabase' AND storage_scope IS NOT NULL)",
                        name="ck_document_storage_location"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    storage_id: Mapped[UUID] = mapped_column(unique=True, default=uuid4)
    storage_backend: Mapped[str] = mapped_column(String(16), default="local", server_default="local")
    storage_scope: Mapped[str | None] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(BigInteger)
    page_count: Mapped[int]
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="ready")
    chunk_count: Mapped[int]
    embedding_model: Mapped[str] = mapped_column(String(255))
    chunk_size: Mapped[int]
    chunk_overlap: Mapped[int]
    extraction_version: Mapped[int] = mapped_column(server_default="0", default=0)
    ocr_pages: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    index_hash: Mapped[str] = mapped_column(String(64))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "position", name="uq_chunk_document_position"),
        CheckConstraint("page > 0 AND position >= 0", name="ck_chunk_position"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    position: Mapped[int]
    vector: Mapped[bytes] = mapped_column(LargeBinary)


class PendingPDFCleanup(Base):
    """A remote upload reservation or a retryable delete after document removal."""

    __tablename__ = "pending_pdf_cleanup"
    storage_id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID]
    storage_scope: Mapped[str] = mapped_column(String(255))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120), default="New conversation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "position", name="uq_message_conversation_position"),
        CheckConstraint("role IN ('user', 'assistant') AND position >= 0", name="ck_message_role_position"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    position: Mapped[int]
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    response_ms: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GeminiCallReservation(Base):
    __tablename__ = "gemini_call_reservations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class CitationRecord(Base):
    __tablename__ = "citations"
    __table_args__ = (CheckConstraint("page > 0", name="ck_citation_page"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    message_id: Mapped[UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    document_name: Mapped[str] = mapped_column(String(255))
    page: Mapped[int] = mapped_column(Integer)
    excerpt: Mapped[str] = mapped_column(Text)


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (UniqueConstraint("owner_id", "request_id", name="uq_operation_request"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[UUID | None] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[UUID | None]
    tool: Mapped[str] = mapped_column(String(24))
    metrics: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PreviewUpload(Base):
    """A private upload ticket and its resumable finalization lease."""

    __tablename__ = "preview_uploads"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    staging_id: Mapped[UUID] = mapped_column(unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(BigInteger)
    digest: Mapped[str] = mapped_column(String(64))
    stage: Mapped[str] = mapped_column(String(24))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    lease_token: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PreviewUsageEvent(Base):
    """Shared sliding-window usage for the request-driven preview."""

    __tablename__ = "preview_usage_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    bucket: Mapped[str] = mapped_column(String(64))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cost: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (Index("ix_preview_usage_bucket_time", "bucket", "seen_at"),
                      Index("ix_preview_usage_time", "seen_at"))


class ReleaseInvitation(Base):
    __tablename__ = "release_invitations"
    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    email_digest: Mapped[str] = mapped_column(String(64))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ReleaseConsent(Base):
    __tablename__ = "release_consents"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    policy_version: Mapped[str] = mapped_column(String(64))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReleaseDocumentApproval(Base):
    __tablename__ = "release_document_approvals"
    content_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
