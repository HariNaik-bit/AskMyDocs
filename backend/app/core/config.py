from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
        env_file_encoding="utf-8",
    )

    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = Field(default=700, ge=100, le=2000)
    chunk_overlap: int = Field(default=100, ge=0)
    retrieval_count: int = Field(default=5, ge=1, le=15)
    min_similarity: float = Field(default=0.25, ge=0, le=1)
    max_pdf_mb: int = Field(default=10, ge=1, le=25)
    max_pdf_pages: int = Field(default=200, ge=1, le=300)
    max_documents: int = Field(default=20, ge=1, le=30)

    @model_validator(mode="after")
    def overlap_fits_chunk(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self
