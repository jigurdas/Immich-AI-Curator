import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from immich_ai_curator.api.architecture_routes import router as architecture_router
from immich_ai_curator.api.routes import router as core_router
from immich_ai_curator.config import validate_startup_config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("immich_ai_curator")

app = FastAPI(title="Immich AI Curator", version="0.1.0")
app.include_router(core_router)
app.include_router(architecture_router)


@app.on_event("startup")
def startup_event() -> None:
    try:
        validate_startup_config()
    except ValueError as exc:
        logger.warning("Configuration validation warning: %s", exc)


@app.get("/health")
def health() -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "immich-ai-curator"})


@app.get("/")
def root() -> JSONResponse:
    return JSONResponse({"message": "Immich AI Curator API is running"})
