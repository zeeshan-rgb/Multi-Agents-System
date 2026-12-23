"""Builds the API. Run with: uvicorn --factory abp.main:create_app"""

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from abp.core.config import Settings, get_settings
from abp.core.db import Database
from abp.core.mail import make_mailer
from abp.identity import accounts, organizations
from abp.integrations.vault import Vault
from abp.model_gateway import api as model_gateway
from abp.model_gateway.gateway import ModelGateway
from abp.model_gateway.providers import default_providers
from abp.model_gateway.types import ModelProvider, ProviderCode
from abp.permissions import list_endpoints, public


def create_app(
    settings: Settings | None = None, providers: Mapping[ProviderCode, ModelProvider] | None = None
) -> FastAPI:
    settings = settings or get_settings()
    vault = Vault.load(settings.secret_keys_file)  # refuses to start without a usable key file
    db = Database(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        db.dispose()

    docs = settings.environment == "development"
    app = FastAPI(
        title="Agentic AI Workforce Platform",
        lifespan=lifespan,
        redoc_url=None,
        docs_url="/docs" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings, app.state.db, app.state.mailer = settings, db, make_mailer(settings)
    app.state.gateway = ModelGateway(db, vault, providers or default_providers())

    @app.middleware("http")
    async def block_cross_site_writes(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Browsers send Origin with cross-site writes. Only our own web app may use the session cookie."""
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin not in (None, settings.web_origin):
            return JSONResponse({"detail": "Request from an unknown site."}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        """The default handler echoes the submitted values, which could include a password."""
        errors = [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse({"detail": errors}, 422)

    @app.get("/health", dependencies=[Depends(public)])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(accounts.router)
    app.include_router(organizations.router)
    app.include_router(model_gateway.router)

    list_endpoints(app)  # refuses to start if any endpoint does not say who may call it
    return app
