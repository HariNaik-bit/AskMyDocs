"""Single-origin container with explicit, fail-closed Vercel environment selection."""
import os
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


def configure_environment():
    if os.getenv("VERCEL") != "1":
        raise RuntimeError("This container requires the Vercel runtime")
    environment = os.getenv("VERCEL_ENV")
    if environment not in {"preview", "production"}:
        raise RuntimeError("A supported Vercel deployment environment is required")
    for key, value in (("VERCEL_PREVIEW", environment == "preview"),
                       ("VERCEL_PRODUCTION", environment == "production")):
        existing = os.getenv(key)
        expected = "true" if value else "false"
        if existing is not None and existing.lower() != expected:
            raise RuntimeError("Container mode conflicts with the deployment environment")
        os.environ[key] = expected


class SPA(StaticFiles):
    async def get_response(self, path, scope):
        if path.split("/", 1)[0] == "api":
            raise HTTPException(404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)


def build_app():
    configure_environment()
    from app.main import app
    app.mount("/", SPA(directory=Path("/app/frontend")), name="frontend")
    return app
