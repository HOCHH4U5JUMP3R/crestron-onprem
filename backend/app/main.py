import asyncio
import contextlib
import logging
import os

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import models  # noqa: F401  (Tabellen registrieren)
from .api import agent, alerts, auth, devices, locations, overview, settings as settings_api, wallboard
from .auth import ensure_admin
from .config import settings
from .db import Base, SessionLocal, engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.secret_key or len(settings.secret_key) < 32:
        raise RuntimeError("APP_SECRET fehlt oder ist kuerzer als 32 Zeichen.")
    Base.metadata.create_all(engine)
    from .migrate import add_missing_columns
    from .runtime_settings import apply as apply_settings
    from .runtime_settings import seed_default_profile
    add_missing_columns(engine)
    with SessionLocal() as db:
        ensure_admin(db)
        seed_default_profile(db)
        apply_settings(db)
    task = None
    if settings.collector_enabled:
        from .collector.runner import loop
        task = asyncio.create_task(loop())
    yield
    if task:
        task.cancel()


app = FastAPI(title="Crestron On-Premise", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key or "unset", session_cookie="cop_session",
                   same_site="strict", https_only=settings.cookie_secure, max_age=12 * 3600)

for r in (auth.router, locations.router, devices.router, agent.router, overview.router, alerts.router, wallboard.router, settings_api.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"ok": True}


# Gebautes Webinterface ausliefern (im Docker-Image unter STATIC_DIR)
if settings.static_dir and os.path.isdir(settings.static_dir):
    app.mount("/assets", StaticFiles(directory=os.path.join(settings.static_dir, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        candidate = os.path.join(settings.static_dir, path)
        if path and os.path.isfile(candidate) and os.path.realpath(candidate).startswith(
                os.path.realpath(settings.static_dir)):
            return FileResponse(candidate)
        return FileResponse(os.path.join(settings.static_dir, "index.html"))
