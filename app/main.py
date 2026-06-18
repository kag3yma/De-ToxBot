from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from .commands import CommandService
from .config import Settings
from .database import Database
from .logging_config import configure_logging
from .moderation_service import ModerationService
from .pipeline import ModerationPipeline
from .rewrite_service import RewriteService
from .vk_client import VKClient


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    configure_logging(settings.log_level)

    db = Database(settings)
    vk = VKClient(settings)
    moderation = ModerationService(settings)
    rewrite = RewriteService(settings)
    commands = CommandService(settings, db, vk)
    pipeline = ModerationPipeline(
        settings=settings,
        db=db,
        vk=vk,
        moderation=moderation,
        rewrite=rewrite,
        commands=commands,
    )

    @asynccontextmanager
    async def lifespan(api: FastAPI):
        db.initialize()
        for admin_id in settings.allowed_user_ids:
            db.set_user_role(admin_id, settings.admin_role_name)
        yield

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.pipeline = pipeline

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name}

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {"status": "ok", "stats": db.stats()}

    @app.get("/stats")
    async def stats() -> dict[str, int]:
        return db.stats()

    @app.post("/moderate/test")
    async def moderate_test(payload: dict[str, str]) -> dict[str, object]:
        result = moderation.moderate(payload.get("text", ""))
        return {
            "action": result.action,
            "toxicity_score": result.toxicity_score,
            "reason": result.reason,
            "matched_terms": result.matched_terms,
            "source": result.source,
        }

    @app.post("/vk/callback", response_class=PlainTextResponse)
    async def vk_callback(event: dict) -> str:
        return await pipeline.process_event(event)

    return app


app = create_app()
