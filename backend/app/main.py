import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.core.config import settings
from app.database.session import init_db, SessionLocal
from app.services.seed import seed
from app.services.common import check_comm_failures
from app.api import auth, transformers, sensors, alerts, maintenance, predictions, datasets, reports

log = logging.getLogger("trafosense")


async def comm_loop():
    while True:
        await asyncio.sleep(settings.COMM_CHECK_INTERVAL)
        try:
            with SessionLocal() as db:
                check_comm_failures(db)
        except Exception:
            log.exception("comm check failed")


@asynccontextmanager
async def lifespan(app):
    init_db()
    settings.PRIVATE_DATA_DIR.mkdir(parents=True, exist_ok=True); settings.MODEL_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        seed(db)
    if not settings.SECRET_FROM_ENV:
        log.warning("SECRET_KEY not set: using a random key; sessions reset on restart. Set it in .env.")
    from app.iot import mqtt_client
    mq = mqtt_client.start()
    task = asyncio.create_task(comm_loop()) if settings.ENABLE_BACKGROUND else None
    yield
    if task: task.cancel()
    if mq: mq.loop_stop()


app = FastAPI(title="TrafoSense API", version="1.0.0", description="Predict Early. Protect Smarter.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Device-Key"])
for r in (auth, transformers, sensors, alerts, maintenance, predictions, datasets, reports):
    app.include_router(r.router, prefix="/api/v1")


@app.exception_handler(StarletteHTTPException)
async def http_err(_: Request, e: StarletteHTTPException):
    return JSONResponse({"success": False, "error": {"status": e.status_code, "message": e.detail}}, status_code=e.status_code)


@app.exception_handler(RequestValidationError)
async def val_err(_: Request, e: RequestValidationError):
    errs = [{"field": ".".join(str(x) for x in er["loc"][1:]), "message": er["msg"]} for er in e.errors()]
    return JSONResponse({"success": False, "error": {"status": 422, "message": "Validation failed", "details": errs}}, status_code=422)


@app.exception_handler(Exception)
async def any_err(_: Request, e: Exception):
    log.exception("Unhandled error")
    return JSONResponse({"success": False, "error": {"status": 500, "message": "Internal server error"}}, status_code=500)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "demo_mode": settings.DEMO_MODE}
