import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DATA_DIRECTORY = Path(__file__).resolve().parents[2] / "data"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
        env_file_encoding="utf-8",
        hide_input_in_errors=True,
    )

    gemini_api_key: str = Field(default="", repr=False)
    app_env: Literal["development", "production"] = "development"
    ai_requests_per_minute: int = Field(default=12, ge=1, le=120)
    ai_requests_global_per_minute: int = Field(default=30, ge=1, le=240)
    gemini_calls_per_minute: int = Field(default=2, ge=1, le=120)
    gemini_calls_per_day: int = Field(default=10, ge=1, le=10000)
    concurrent_uploads: int = Field(default=2, ge=1, le=8)
    gemini_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_revision: str | None = None
    chunk_size: int = Field(default=700, ge=100, le=2000)
    chunk_overlap: int = Field(default=100, ge=0)
    retrieval_count: int = Field(default=5, ge=1, le=15)
    min_similarity: float = Field(default=0.25, ge=0, le=1)
    rag_context_chars: int = Field(default=20000, ge=1000, le=64000)
    rag_context_chunks: int = Field(default=48, ge=5, le=100)
    rag_output_tokens: int = Field(default=4500, ge=512, le=12000)
    ocr_enabled: bool = True
    tesseract_cmd: str = ""
    ocr_tessdata_path: str = ""
    ocr_languages: str = Field(default="eng", pattern=r"^[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*$", max_length=80)
    ocr_dpi: int = Field(default=225, ge=100, le=350)
    ocr_timeout_seconds: int = Field(default=12, ge=1, le=45)
    ocr_max_pages: int = Field(default=12, ge=1, le=50)
    ocr_max_pixels: int = Field(default=6_000_000, ge=100_000, le=12_000_000)
    agent_max_calls: int = Field(default=6, ge=1, le=12)
    agent_timeout_seconds: int = Field(default=55, ge=5, le=120)
    max_pdf_mb: int = Field(default=10, ge=1, le=25, validation_alias=AliasChoices("MAX_PDF_MB", "MAX_UPLOAD_SIZE", "max_pdf_mb"))
    max_pdf_pages: int = Field(default=200, ge=1, le=300)
    max_documents: int = Field(default=20, ge=1, le=30)
    database_url: str = Field(default="", repr=False)
    jwt_secret_key: str = Field(default="", min_length=0, repr=False)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=10, ge=1, le=30)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    refresh_cookie_secure: bool = False
    jwt_secret_path: Path = DATA_DIRECTORY / ".jwt-secret"
    pdf_storage_path: Path = DATA_DIRECTORY / "pdf"
    faiss_storage_path: Path = DATA_DIRECTORY / "faiss"
    pdf_storage_backend: Literal["local", "supabase"] = "local"
    supabase_storage_url: str = ""
    supabase_storage_bucket: str = ""
    supabase_storage_key: str = Field(default="", repr=False)
    faiss_cache_enabled: bool = True
    vercel_preview: bool = False
    vercel_production: bool = False
    release_max_users: int = Field(default=10, ge=1, le=20)
    release_signups_per_day: int = Field(default=3, ge=1, le=5)
    release_user_requests_per_minute: int = Field(default=60, ge=1, le=120)
    release_ip_requests_per_minute: int = Field(default=120, ge=1, le=240)
    release_storage_bytes: int = Field(default=400_000_000, ge=20_971_520, le=400_000_000)
    cron_secret: str = Field(default="", repr=False)

    @property
    def hosted(self):
        return self.vercel_preview or self.vercel_production

    preview_storage_read_budget: int = Field(default=3_000_000_000, gt=0, le=3_000_000_000)
    cors_origins: list[str] = [
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:5174", "http://127.0.0.1:5174",
    ]
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    chat_context_questions: int = Field(default=3, ge=0, le=10)

    @model_validator(mode="after")
    def overlap_fits_chunk(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if self.jwt_secret_key and len(self.jwt_secret_key.encode()) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes")
        if "*" in self.cors_origins or "*" in self.trusted_hosts:
            raise ValueError("Use explicit CORS origins and trusted hosts")
        object_settings = (self.supabase_storage_url, self.supabase_storage_bucket, self.supabase_storage_key)
        if (self.pdf_storage_backend == "supabase" or any(object_settings)) and not all(object_settings):
            raise ValueError("Set the Supabase Storage URL, private bucket and server key together")
        if self.gemini_calls_per_minute > self.gemini_calls_per_day:
            raise ValueError("Gemini calls per minute cannot exceed the daily budget")
        if self.vercel_preview and self.vercel_production:
            raise ValueError("Select exactly one hosted environment")
        if self.hosted and (
            self.app_env != "production" or not self.database_url or self.pdf_storage_backend != "supabase" or self.faiss_cache_enabled
        ):
            raise ValueError("Preview requires production security, PostgreSQL and private Supabase with local FAISS cache disabled")
        if self.vercel_production:
            if (len(self.cron_secret) < 43 or len(set(self.cron_secret)) < 16
                    or self.cron_secret == self.jwt_secret_key):
                raise ValueError("Production requires an independent random CRON_SECRET")
            if self.gemini_calls_per_minute != 2 or self.gemini_calls_per_day != 10:
                raise ValueError("The shared release budget is fixed at two calls per minute and ten per day")
            if self.gemini_model != "gemini-3.5-flash-lite":
                raise ValueError("The release requires the reviewed free Gemini model")
            if (self.supabase_storage_url != "https://lgimxeorcsofqoufbjdu.supabase.co"
                    or self.supabase_storage_bucket != "private-pdfs"):
                raise ValueError("The release requires the existing private storage project")
            if len(self.cors_origins) != 1 or len(self.trusted_hosts) != 1:
                raise ValueError("Production requires a single approved origin and hostname")
            if urlsplit(self.cors_origins[0]).hostname != self.trusted_hosts[0]:
                raise ValueError("The production origin and hostname must agree")
        if self.app_env == "production":
            from app.database import postgres_url

            if (not self.database_url or not self.gemini_api_key or len(self.jwt_secret_key) < 43
                    or len(set(self.jwt_secret_key)) < 16):
                raise ValueError("Production requires DATABASE_URL, GEMINI_API_KEY and a random JWT_SECRET_KEY")
            if not self.refresh_cookie_secure:
                raise ValueError("Production requires REFRESH_COOKIE_SECURE=true")
            database = postgres_url(self.database_url)
            if database.query.get("sslmode") != "verify-full":
                raise ValueError("Production requires PostgreSQL TLS with sslmode=verify-full")
            if self.vercel_preview and (
                "-pooler" in (database.host or "").split(".")[0]
                or not re.fullmatch(r"-csearch_path=askmydocs_preview_[a-z0-9_]{1,30}",
                                    str(database.query.get("options", "")))
                or database.query.get("channel_binding") != "require"
                or database.query.get("sslrootcert") != "system"
            ):
                raise ValueError("Preview requires the direct Neon URL, required channel binding, system trust, "
                                 "and an isolated askmydocs_preview_* search path")
            if self.vercel_production and (
                "-pooler" in (database.host or "").split(".")[0]
                or database.query.get("options") != "-csearch_path=public"
                or database.query.get("channel_binding") != "require"
                or database.query.get("sslrootcert") != "system"
            ):
                raise ValueError("Production requires direct PostgreSQL, public schema and strict TLS with channel binding")
            if not self.cors_origins or any(
                (url := urlsplit(origin)).scheme != "https" or not url.hostname or url.username
                or url.path or url.query or url.fragment or "*" in origin for origin in self.cors_origins
            ):
                raise ValueError("Production requires exact HTTPS CORS origins")
            if not self.trusted_hosts or any("*" in host for host in self.trusted_hosts):
                raise ValueError("Production requires explicit trusted hostnames")
        return self
