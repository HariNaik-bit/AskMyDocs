from contextlib import asynccontextmanager
from secrets import token_urlsafe

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import auth, conversations, documents
from app.core.config import Settings
from app.core.security import load_secret, passwords
from app.database import session_factory
from app.rag.gemini import GeminiGenerator
from app.services.library import Library
from app.services.workspace import RagEngine


def create_app(settings: Settings | None = None, *, encoder=None, generator=None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    factory = session_factory(settings.database_url) if settings.database_url else None

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if factory is not None:
                factory.kw["bind"].dispose()

    app = FastAPI(title="AskMyDocs", version="0.4.0", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-AskMyDocs-Session"])
    app.state.settings = settings
    app.state.db = factory
    app.state.jwt_secret = load_secret(settings.jwt_secret_key, settings.jwt_secret_path) if factory else ""
    app.state.dummy_password_hash = passwords.hash(token_urlsafe(24)) if factory else ""
    app.state.auth_limits = auth.AuthRateLimiter()
    if generator is None:
        generator = GeminiGenerator(settings.gemini_api_key, settings.gemini_model, settings.rag_output_tokens)
    app.state.library = Library(settings, RagEngine(settings, generator, encoder))
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(conversations.router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        details = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
