from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints


class DocumentInfo(BaseModel):
    id: UUID
    name: str
    size: int
    page_count: int
    chunk_count: int
    status: str = "ready"
    uploaded_at: datetime | None = None


Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AskRequest(BaseModel):
    question: Question
    document_ids: list[UUID] | None = Field(default=None, max_length=30)
    previous_questions: list[Question] = Field(default_factory=list, max_length=10)
    conversation_id: UUID | None = None
    regenerate: bool = False


class Citation(BaseModel):
    document_id: UUID | None
    document_name: str
    page: int
    excerpt: str


class Answer(BaseModel):
    answer: str
    citations: list[Citation]
    retrieval_ms: float
    generation_ms: float
    conversation_id: UUID | None = None


class SearchRequest(BaseModel):
    query: Question
    document_ids: list[UUID] | None = Field(default=None, max_length=30)


class Evidence(BaseModel):
    source_id: int
    quote: str = Field(min_length=12, max_length=1800)


class GeneratedAnswer(BaseModel):
    insufficient: bool
    answer: str = Field(max_length=8000)
    evidence: list[Evidence] = Field(max_length=15)
