from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator


class DocumentInfo(BaseModel):
    id: UUID
    name: str
    size: int
    page_count: int
    chunk_count: int
    status: str = "ready"
    uploaded_at: datetime | None = None
    ocr_pages: list[dict] = Field(default_factory=list)


Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AskRequest(BaseModel):
    question: Question
    document_ids: list[UUID] | None = Field(default=None, max_length=30)
    previous_questions: list[Question] = Field(default_factory=list, max_length=10)
    conversation_id: UUID | None = None
    regenerate: bool = False
    request_id: UUID | None = None
    tool: Literal["auto", "search", "summary", "comparison", "questions", "keywords"] = "auto"
    summary_format: Literal["short", "detailed", "bullets", "sections", "takeaways"] = "short"
    page_from: int | None = Field(default=None, ge=1, le=300)
    page_to: int | None = Field(default=None, ge=1, le=300)
    criteria: str = Field(default="", max_length=500)
    question_count: int = Field(default=5, ge=1, le=12)
    difficulty: Literal["beginner", "intermediate", "advanced"] = "beginner"
    question_type: Literal["study", "short-answer", "descriptive", "interview"] = "study"

    @model_validator(mode="after")
    def check_page_range(self):
        if self.page_from and self.page_to and self.page_from > self.page_to:
            raise ValueError("First page must be at or before last page.")
        return self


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
    tool: str = "search"
    support: Literal["supported", "partial", "insufficient", "unavailable"] = "unavailable"
    verification_ms: float = 0
    retrieved_chunks: int = 0
    model_calls: int = 0
    total_ms: float = 0
    routing_ms: float = 0
    suggestions: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class SearchRequest(BaseModel):
    query: Question
    document_ids: list[UUID] | None = Field(default=None, max_length=30)


class Evidence(BaseModel):
    source_id: int
    quote: str = Field(min_length=12, max_length=1800)


class GeneratedAnswer(BaseModel):
    insufficient: bool
    answer: str = Field(max_length=8000)
    evidence: list[Evidence] = Field(max_length=32)
