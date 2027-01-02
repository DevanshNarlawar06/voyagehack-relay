"""FastAPI application factory. `relay.bootstrap` supplies the production services."""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from relay.api.access_routes import router as access_router
from relay.api.chat_app_routes import router as chat_app_router
from relay.api.company_routes import router as company_router
from relay.api.deps import ApiServices
from relay.api.document_routes import router as document_router
from relay.api.evaluation_routes import router as evaluation_router
from relay.api.hiring_routes import router as hiring_router
from relay.api.import_routes import router as import_router
from relay.api.intake_routes import router as intake_router
from relay.api.leave_routes import router as leave_router
from relay.api.routers import router
from relay.api.status_routes import router as status_router
from relay.api.talent_routes import router as talent_router
from relay.api.workflow_routes import router as workflow_router

_DEFAULT_CONSOLE_ORIGIN = "http://localhost:3000"


def create_app(services: ApiServices) -> FastAPI:
    """Build the API. OpenAPI is published at `/docs` and `/openapi.json`."""
    app = FastAPI(title="Relay API", version="1")
    app.state.services = services
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[os.environ.get("RELAY_CONSOLE_ORIGIN", _DEFAULT_CONSOLE_ORIGIN)],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(intake_router)
    app.include_router(hiring_router)
    app.include_router(leave_router)
    app.include_router(company_router)
    app.include_router(workflow_router)
    app.include_router(talent_router)
    app.include_router(evaluation_router)
    app.include_router(chat_app_router)
    app.include_router(import_router)
    app.include_router(access_router)
    app.include_router(document_router)
    app.include_router(status_router)
    return app
