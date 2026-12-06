"""FastAPI application factory."""
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import analyses, dashboard, health, invoices, languages, outbound, tasks, voice
from app.core.config import Settings, get_settings
from app.core.body_limit import BodyLimitMiddleware
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.database.connection import create_db_engine, create_session_factory, init_db

logger = logging.getLogger("recoverai")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_db_engine(settings.database_url)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        init_db(engine)
        logger.info("RecoverAI API started (env=%s)", settings.app_env)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(BodyLimitMiddleware)
    register_exception_handlers(app)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(invoices.router)
    api.include_router(dashboard.router)
    api.include_router(tasks.router)
    api.include_router(languages.router)
    api.include_router(voice.router)
    api.include_router(analyses.router)
    api.include_router(outbound.router)
    app.include_router(api)
    return app


app = create_app()
