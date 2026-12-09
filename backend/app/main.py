from contextlib import asynccontextmanager
import json
import logging
from secrets import token_urlsafe
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import auth, conversations, documents
from app.core.config import Settings
from app.core.preview_health_host import PreviewHealthHostMiddleware, deployment_health_host
from app.core.security import load_secret, passwords
from app.database import session_factory
from app.rag.gemini import GeminiGenerator
from app.services.gemini_budget import GeminiBudget
from app.services.library import Library
from app.services.readiness import check_dependencies
from app.services.workspace import RagEngine

logger = logging.getLogger("uvicorn.error")

class OperationalHeaders:
    def __init__(self, app, *, production):
        self.app = app
        self.production = production

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex
        started = perf_counter()

        async def add_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
                if self.production:
                    headers["Strict-Transport-Security"] = "max-age=31536000"
                if self.production and scope["path"] != "/ready":
                    logger.info(json.dumps({
                        "id": request_id, "method": scope["method"],
                        "route": getattr(scope.get("route"), "path", "unmatched"),
                        "status": message["status"],
                        "response_headers_ms": round((perf_counter() - started) * 1000, 1),
                    }))
            await send(message)

        await self.app(scope, receive, add_headers)


def create_app(settings: Settings | None = None, *, encoder=None, generator=None, storage_transport=None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    factory = session_factory(settings.database_url) if settings.database_url else None

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            app.state.library.close()
            if factory is not None:
                factory.kw["bind"].dispose()

    app = FastAPI(title="AskMyDocs", version="1.0.0rc1", lifespan=lifespan)
    health_host = deployment_health_host(production=settings.vercel_production) if settings.hosted else None
    if health_host:
        app.add_middleware(PreviewHealthHostMiddleware, allowed_hosts=settings.trusted_hosts,
                           deployment_host=health_host)
    else:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-AskMyDocs-Session"])
    app.add_middleware(OperationalHeaders, production=settings.app_env == 'production')
    app.state.settings = settings
    app.state.db = factory
    app.state.jwt_secret = load_secret(settings.jwt_secret_key, settings.jwt_secret_path) if factory else ""
    app.state.dummy_password_hash = passwords.hash(token_urlsafe(24)) if factory else ""
    app.state.auth_limits = auth.AuthRateLimiter()
    app.state.ai_limits = auth.AuthRateLimiter()
    if generator is None:
        budget = (GeminiBudget(factory, per_minute=settings.gemini_calls_per_minute,
                               per_day=settings.gemini_calls_per_day,
                               schema='askmydocs_preview_vercel' if settings.vercel_production else None)
                  if settings.app_env == "production" else None)
        generator = GeminiGenerator(settings.gemini_api_key, settings.gemini_model, settings.rag_output_tokens,
                                   reserve=budget.reserve if budget else None)
    app.state.library = Library(settings, RagEngine(settings, generator, encoder), storage_transport=storage_transport)
    if settings.hosted:
        from app.api.preview_uploads import router as preview_uploads
        from app.services.preview_controls import SharedPDFSlot, SharedUsage

        app.state.auth_limits = SharedUsage(factory, "auth")
        app.state.ai_limits = SharedUsage(factory, "ai")
        app.state.library.processing_slots = SharedPDFSlot(factory.kw["bind"])
        reads = SharedUsage(factory, "supabase", schema="askmydocs_preview_vercel" if settings.vercel_production else None)
        app.state.library.remote_pdfs.reserve_read = lambda byte_limit: reads.allow_read(
            byte_limit, settings.preview_storage_read_budget)
        app.include_router(preview_uploads)
    if settings.vercel_production:
        from app.core.release_access import ReleaseBoundary
        from app.api.release import router as release_router
        app.add_middleware(ReleaseBoundary, factory=factory, settings=settings)
        app.include_router(release_router)
    app.state.upload_slots = app.state.library.processing_slots
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(conversations.router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        details = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.get("/api/release-policy")
    def release_policy():
        return {"restricted": settings.vercel_production, "version": "india-adult-demo-2026-12-09"}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def readiness():
        if not check_dependencies(factory, settings, app.state.library):
            return JSONResponse(status_code=503, content={"status": "unavailable"})
        encoder_ready = getattr(app.state.library.rag.encoder, "model", None) is not None
        return {"status": "ready", "version": app.version, "embedding_model_loaded": encoder_ready}

    return app


app = create_app()
