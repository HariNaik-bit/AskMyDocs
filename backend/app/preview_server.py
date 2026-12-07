"""Single-origin Vercel preview entry point."""
import os
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from app.main import app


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


if os.getenv("VERCEL") == "1" and os.getenv("VERCEL_ENV") != "preview":
    raise RuntimeError("This image is restricted to Vercel Preview deployments")

app.mount("/", SPA(directory=Path("/app/frontend")), name="frontend")
