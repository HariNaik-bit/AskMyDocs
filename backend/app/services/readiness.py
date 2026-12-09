"""Classify readiness failures without serializing external errors."""
from contextlib import contextmanager
from enum import StrEnum
import json
import logging
import os
from pathlib import Path
from socket import gaierror
from ssl import SSLError, SSLCertVerificationError
from tempfile import TemporaryFile
from time import perf_counter

import httpx
from psycopg import pq
from sqlalchemy import column, select, table, text
from sqlalchemy.exc import SQLAlchemyError

from app.models import GeminiCallReservation

logger = logging.getLogger("uvicorn.error")
DEBIAN_CA_BUNDLE = Path("/etc/ssl/certs/ca-certificates.crt")
STRICT_TLS = {
    "sslmode": "verify-full",
    "sslrootcert": "system",
    "channel_binding": "require",
}


class Category(StrEnum):
    UNSET = "database_unset"
    AUTH = "authentication"
    PASSWORD = "password_authentication"
    DNS = "dns"
    TLS = "tls"
    TLS_CERTIFICATE = "tls_certificate"
    TLS_HOSTNAME = "tls_hostname"
    TLS_TRUST_STORE = "tls_trust_store"
    CHANNEL_BINDING = "channel_binding"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    CONNECTION_REFUSED = "connection_refused"
    CONNECTION_OPTIONS = "connection_options"
    SCHEMA_MISMATCH = "schema_mismatch"
    SCHEMA_MISSING = "schema_missing"
    REVISION_MISMATCH = "revision_mismatch"
    TABLE_MISSING = "table_missing"
    COLUMN_MISSING = "column_missing"
    PERMISSION = "permission_denied"
    DATABASE_QUERY = "database_query"
    BUCKET_MISSING = "bucket_not_found"
    BUCKET_PUBLIC = "bucket_not_private"
    BUCKET_METADATA = "invalid_bucket_metadata"
    UPSTREAM = "upstream_error"
    HTTP_STATUS = "http_status"
    IO = "io"


class ReadinessFailure(OSError):
    def __init__(self, category: Category, message: str = ""):
        super().__init__(message)
        self.category = Category(category)


PG_CATEGORIES = {
    "28P01": Category.PASSWORD,
    "42501": Category.PERMISSION,
    "3F000": Category.SCHEMA_MISSING,
    "42P01": Category.TABLE_MISSING,
    "42703": Category.COLUMN_MISSING,
}
# libpq does not attach SQLSTATE to many errors before connection startup.
# Inspect the driver message only here and return an allowlisted category.
LIBPQ_CATEGORIES = (
    (("could not translate host name", "could not resolve", "name or service not known"), Category.DNS),
    (("channel binding",), Category.CHANNEL_BINDING),
    (("root certificate file", "could not load system root certificates",
      "could not load default certificates", "failed to load system root",
      "no certificate or crl found"), Category.TLS_TRUST_STORE),
    (("does not match host name", "hostname mismatch"), Category.TLS_HOSTNAME),
    (("certificate verify failed", "certificate validation failed"), Category.TLS_CERTIFICATE),
    (("ssl error", "tls error", "ssl is required", "does not support ssl",
      "ssl syscall", "ssl negotiation"), Category.TLS),
    (("password authentication failed", "no password supplied"), Category.PASSWORD),
    (("authentication failed", "no pg_hba.conf entry", "sasl authentication failed"), Category.AUTH),
    (("invalid connection option", "invalid sslmode value", "unsupported startup parameter",
      "invalid startup option"), Category.CONNECTION_OPTIONS),
    (("timed out", "timeout expired"), Category.TIMEOUT),
    (("connection refused",), Category.CONNECTION_REFUSED),
)


def _database_category(error: SQLAlchemyError, check: str) -> Category:
    original = getattr(error, "orig", None)
    state = getattr(original, "sqlstate", None)
    if not isinstance(state, str):
        state = ''
    if state in PG_CATEGORIES:
        return PG_CATEGORIES[state]
    if state.startswith("28"):
        return Category.AUTH
    if check == "neon_connection":
        message = str(original).lower() if original is not None else ""
        for phrases, category in LIBPQ_CATEGORIES:
            if any(phrase in message for phrase in phrases):
                return category
        return Category.CONNECTION
    return Category.DATABASE_QUERY


def bucket_failure_category(error: httpx.HTTPError) -> Category:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return {
            401: Category.AUTH,
            403: Category.PERMISSION,
            404: Category.BUCKET_MISSING,
        }.get(status, Category.UPSTREAM if status >= 500 else Category.HTTP_STATUS)
    if isinstance(error, httpx.TimeoutException):
        return Category.TIMEOUT
    cause = error.__cause__
    while cause is not None:
        if isinstance(cause, gaierror):
            return Category.DNS
        if isinstance(cause, SSLCertVerificationError):
            return Category.TLS_CERTIFICATE
        if isinstance(cause, SSLError):
            return Category.TLS
        cause = cause.__cause__
    return Category.CONNECTION


class ReadinessChecks:
    def __init__(self):
        self.passed = True

    @contextmanager
    def check(self, name: str):
        start = perf_counter()
        category = None
        try:
            yield
        except ReadinessFailure as error:
            category = error.category
        except SQLAlchemyError as error:
            category = _database_category(error, name)
        except OSError:
            category = Category.IO
        if category is not None:
            self.passed = False
        logger.info(json.dumps({
            "check": name,
            "status": "pass" if category is None else "fail",
            "error_category": category,
            "elapsed_ms": round((perf_counter() - start) * 1000, 1),
        }))


def check_dependencies(factory, settings, library) -> bool:
    checks = ReadinessChecks()
    hosted_preview = settings.vercel_preview and os.getenv("VERCEL") == "1" and os.getenv("VERCEL_ENV") == "preview"
    hosted_production = settings.vercel_production
    if hosted_production:
        with checks.check("production_environment"):
            if os.getenv("VERCEL") != "1" or os.getenv("VERCEL_ENV") != "production":
                raise ReadinessFailure(Category.CONNECTION_OPTIONS)
    if hosted_preview or hosted_production:
        with checks.check("debian_ca_bundle"):
            if os.getenv("SSL_CERT_FILE") != str(DEBIAN_CA_BUNDLE):
                raise ReadinessFailure(Category.TLS_TRUST_STORE)
            with DEBIAN_CA_BUNDLE.open("rb") as bundle:
                if not bundle.read(1):
                    raise ReadinessFailure(Category.TLS_TRUST_STORE)
    session = None
    try:
        with checks.check("neon_connection"):
            if factory is None:
                raise ReadinessFailure(Category.UNSET)
            session = factory()
            session.execute(text("SELECT 1"))
        if checks.passed and (hosted_preview or hosted_production):
            with checks.check("neon_strict_tls"):
                connection = session.connection().connection.driver_connection
                parameters = connection.info.get_parameters()
                if (pq.__impl__ != "binary" or not connection.pgconn.ssl_in_use
                        or any(parameters.get(key) != value for key, value in STRICT_TLS.items())):
                    raise ReadinessFailure(Category.TLS)
        if checks.passed and settings.vercel_preview:
            with checks.check("preview_schema"):
                expected = factory.kw["bind"].url.query["options"].removeprefix("-csearch_path=")
                schema, permitted = session.execute(text(
                    "SELECT current_schema(), has_schema_privilege(current_schema(), 'USAGE')"
                )).one()
                if schema != expected:
                    raise ReadinessFailure(Category.SCHEMA_MISMATCH)
                if permitted is not True:
                    raise ReadinessFailure(Category.PERMISSION)
            if checks.passed and (hosted_preview or hosted_production):
                with checks.check("preview_revision_0006"):
                    version = table("alembic_version", column("version_num"), schema=expected)
                    if session.execute(select(version.c.version_num)).scalars().all() != ["0006"]:
                        raise ReadinessFailure(Category.REVISION_MISMATCH)
        if checks.passed and hosted_production:
            with checks.check("production_schema_revision"):
                if session.execute(text("SELECT current_schemas(false)")).scalar_one() != ["public"]:
                    raise ReadinessFailure(Category.SCHEMA_MISMATCH)
                if session.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all() != ["0007"]:
                    raise ReadinessFailure(Category.REVISION_MISMATCH)
                if session.execute(text("SELECT version_num FROM askmydocs_preview_vercel.alembic_version")).scalars().all() != ["0006"]:
                    raise ReadinessFailure(Category.REVISION_MISMATCH)
            if checks.passed:
                with checks.check("production_controls"):
                    from app.models import ReleaseConsent, ReleaseInvitation, ReleaseDocumentApproval, PreviewUpload
                    for model in (ReleaseConsent, ReleaseInvitation, ReleaseDocumentApproval, PreviewUpload):
                        session.execute(select(model).limit(0))
                    for name in ("gemini_call_reservations", "preview_usage_events"):
                        relation = "askmydocs_preview_vercel." + name
                        for permission in ("SELECT", "INSERT", "DELETE"):
                            if not session.execute(text("SELECT has_table_privilege(current_user, :relation, :permission)"),
                                                   {"relation": relation, "permission": permission}).scalar_one():
                                raise ReadinessFailure(Category.PERMISSION)
        if checks.passed and settings.app_env == "production":
            with checks.check("gemini_quota_table"):
                if settings.vercel_production:
                    session.execute(text("SELECT id FROM askmydocs_preview_vercel.gemini_call_reservations LIMIT 1"))
                else:
                    session.execute(select(GeminiCallReservation.id).limit(1))
    finally:
        if session is not None:
            with checks.check("neon_session_cleanup"):
                session.close()

    if library.remote_pdfs is not None:
        with checks.check("supabase_private_bucket"):
            if settings.vercel_production:
                library.remote_pdfs.require_private_bucket(require_pdf_limits=True)
            else:
                library.remote_pdfs.require_private_bucket()
    for name, store in (
        ("local_pdf_storage", library.pdfs if settings.pdf_storage_backend == "local" else None),
        ("local_faiss_storage", library.indexes),
    ):
        if store is not None:
            with checks.check(name):
                store.root.mkdir(parents=True, exist_ok=True)
                with TemporaryFile(dir=store.root):
                    pass
    return checks.passed
