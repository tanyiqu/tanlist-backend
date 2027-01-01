"""统一业务异常与错误响应。"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """携带 HTTP 状态码与统一错误码的业务异常。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details

    def to_response(self) -> JSONResponse:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            error["details"] = self.details
        return JSONResponse(status_code=self.status_code, content={"error": error})


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    return AppError(status_code, code, message, details).to_response()


def not_found(message: str = "资源不存在") -> AppError:
    return AppError(404, "NOT_FOUND", message)


def validation_error(message: str = "请求参数不合法", field: str | None = None, reason: str | None = None) -> AppError:
    details = None
    if field is not None:
        details = [{"field": field, "reason": reason or message}]
    return AppError(422, "VALIDATION_ERROR", message, details)


def _readable_reason(err: dict[str, Any]) -> str:
    etype = err.get("type", "")
    msg = str(err.get("msg", "参数不合法"))
    if etype == "extra_forbidden":
        return "不支持的字段"
    if etype == "missing":
        return "字段必填"
    if etype.startswith("string_too_long"):
        return "内容超出长度限制"
    if etype.startswith("string_too_short"):
        return "内容过短"
    if msg.startswith("Value error, "):
        return msg[len("Value error, "):]
    return msg.replace("Input should be", "应为")


def _field_name(loc: tuple[Any, ...]) -> str:
    parts = [str(p) for p in loc]
    if parts and parts[0] in {"body", "query", "path", "header", "cookie"}:
        parts = parts[1:]
    return ".".join(parts)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return exc.to_response()

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = list(exc.errors())
        details = [
            {"field": _field_name(tuple(err.get("loc", ()))), "reason": _readable_reason(err)}
            for err in errors
        ]
        code = "VALIDATION_ERROR"
        if errors and all(
            "recurrence_rule" in [str(p) for p in err.get("loc", ())] for err in errors
        ):
            code = "INVALID_RECURRENCE"
        return JSONResponse(
            status_code=422,
            content={"error": {"code": code, "message": "请求参数不合法", "details": details}},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapping = {
            401: ("UNAUTHORIZED", "请先登录"),
            403: ("FORBIDDEN", "没有权限执行此操作"),
            404: ("NOT_FOUND", "资源不存在"),
            405: ("VALIDATION_ERROR", "请求方法不被允许"),
            409: ("CONFLICT", "操作冲突"),
            429: ("RATE_LIMITED", "操作过于频繁，请稍后再试"),
        }
        code, message = mapping.get(exc.status_code, ("VALIDATION_ERROR", "请求无法处理"))
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        import logging

        logging.getLogger("tanlist").exception(
            "未处理异常 %s %s", request.method, request.url.path
        )
        return error_response(500, "INTERNAL_ERROR", "服务器内部错误，请稍后重试")
