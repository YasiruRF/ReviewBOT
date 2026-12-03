from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.middleware.security import SecurityMiddleware
from app.api.routes.auth import router as auth_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.health import router as health_router
from app.api.routes.providers import router as providers_router
from app.api.routes.webhooks import router as webhooks_router
from app.config.logging import configure_logging
from app.config.settings import Settings, get_settings
from app.db.base import Base
from app.db.session import get_engine


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Ensure tables exist in local SQLite dev/test; Postgres uses Alembic migrations
        if cfg.database_url.startswith("sqlite"):
            Base.metadata.create_all(bind=get_engine(cfg.database_url))
        yield

    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )
    app.add_middleware(
        SecurityMiddleware,
        max_payload_bytes=cfg.max_webhook_payload_bytes,
        rate_limit_per_minute=cfg.rate_limit_requests_per_minute,
    )

    app.include_router(health_router)
    app.include_router(webhooks_router)
    app.include_router(auth_router)
    app.include_router(providers_router)
    app.include_router(dashboard_router)

    return app


app = create_app()
