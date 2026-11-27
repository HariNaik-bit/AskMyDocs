"""The Phase 2 in-memory HTTP adapter retained for regression tests."""

from fastapi import FastAPI

from legacy_routes import router
from legacy_workspace import Workspace


def create_app(settings, *, generator, encoder=None):
    app = FastAPI()
    app.state.settings = settings
    app.state.workspace = Workspace(settings, generator, encoder)
    app.include_router(router)
    return app
