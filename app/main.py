"""FastAPI 应用入口。"""
from __future__ import annotations

import logging
import time
import uuid
from logging.handlers import TimedRotatingFileHandler

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.timeutil import format_api_dt, utc_now
from app.db.session import SessionLocal

logger = logging.getLogger("tanlist")


def setup_logging(settings: Settings) -> None:
    root = logging.getLogger()
    if getattr(root, "_tanlist_configured", False):  # pragma: no cover
        return
    root.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    handlers: list[logging.Handler] = [stream_handler]

    try:
        log_path = settings.log_file_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = TimedRotatingFileHandler(
            str(log_path), when="midnight", backupCount=14, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)
    except OSError:  # pragma: no cover - 只读文件系统等场景
        logger.warning("无法写入日志文件，仅输出到控制台")

    for handler in handlers:
        root.addHandler(handler)
    root._tanlist_configured = True  # type: ignore[attr-defined]


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings)

    is_prod = settings.is_production
    app = FastAPI(
        title="一曲清单 API",
        description="自托管个人待办与日程清单应用后端接口",
        version="1.0.0",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    register_exception_handlers(app)

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        )

    app.include_router(api_router, prefix="/api/v1")

    @app.middleware("http")
    async def _request_logging(request: Request, call_next):  # type: ignore[no-untyped-def]
        started = time.perf_counter()
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        try:
            response: Response = await call_next(request)
        except Exception:
            elapsed = (time.perf_counter() - started) * 1000
            logger.exception(
                "request method=%s path=%s status=500 duration_ms=%.1f request_id=%s",
                request.method,
                request.url.path,
                elapsed,
                request_id,
            )
            raise
        elapsed = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request method=%s path=%s status=%s duration_ms=%.1f request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed,
            request_id,
        )
        return response

    def _database_ok() -> bool:
        session = SessionLocal()
        try:
            session.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError:
            return False
        finally:
            session.close()

    @app.get("/", tags=["health"], summary="服务与数据库状态")
    def service_status():
        db_ok = _database_ok()
        payload = {
            "service": "一曲清单 API",
            "status": "ok" if db_ok else "error",
            "version": app.version,
            "database": "ok" if db_ok else "error",
            "time": format_api_dt(utc_now()),
        }
        if db_ok:
            return payload
        return JSONResponse(status_code=503, content=payload)

    @app.get("/healthz", tags=["health"])
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    def readyz():
        if _database_ok():
            return {"status": "ok", "database": "ok"}
        return JSONResponse(status_code=503, content={"status": "error"})

    return app


app = create_app()
