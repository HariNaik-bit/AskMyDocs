from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.workspace import router
from app.core.config import Settings
from app.rag.gemini import GeminiGenerator
from app.services.workspace import Workspace


def create_app(settings: Settings | None = None, *, encoder=None, generator=None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    app = FastAPI(title="AskMyDocs", version="0.2.0")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    app.state.settings = settings
    if generator is None:
        generator = GeminiGenerator(settings.gemini_api_key, settings.gemini_model)
    app.state.workspace = Workspace(settings, generator, encoder)
    app.include_router(router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
