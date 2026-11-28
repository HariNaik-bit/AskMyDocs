from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.workspace import Citation, DocumentInfo


class ConversationInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class RenameConversation(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class SavedMessage(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    response_ms: float | None
    document_ids: list[UUID]
    citations: list[Citation] = Field(default_factory=list)
    assessment: dict = Field(default_factory=dict)


class Dashboard(BaseModel):
    document_count: int
    conversation_count: int
    question_count: int
    chunk_count: int
    recent_documents: list[DocumentInfo]
    recent_conversations: list[ConversationInfo]
