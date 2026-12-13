"""Structured English error codes and application exception base for KnowWeave."""
from __future__ import annotations

from typing import Any


def coerce_error_code(
    error_code: str | None,
    default_code: str,
    *,
    detail: str | None = None,
) -> tuple[str, str]:
    """Normalize a raw error code/message into `(error_code, detail)` for domain exception subclasses."""
    raw = str(error_code or default_code).strip() or default_code
    code = raw if raw.startswith("ERR_") else default_code
    det = detail if detail is not None else (code if raw.startswith("ERR_") else raw)
    return code, det


def error_payload(
    error_code: str,
    params: dict[str, Any] | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    """Build a canonical structured error/notice payload."""
    code = str(error_code or "ERR_UNKNOWN").strip() or "ERR_UNKNOWN"
    clean_params = dict(params) if params is not None else {}
    return {
        "detail": detail if detail is not None else code,
        "error_code": code,
        "params": clean_params,
    }


class AppError(Exception):
    """Structured domain/API exception emitting `{detail, error_code, params}`."""

    def __init__(
        self,
        error_code: str,
        status_code: int = 400,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.error_code = str(error_code or "ERR_UNKNOWN").strip() or "ERR_UNKNOWN"
        self.status_code = int(status_code)
        self.params: dict[str, Any] = dict(params) if params is not None else {}
        self.detail = detail if detail is not None else self.error_code
        self.headers = dict(headers) if headers is not None else None
        super().__init__(self.detail)

    def __str__(self) -> str:
        return self.detail

    def to_payload(self) -> dict[str, Any]:
        return error_payload(self.error_code, self.params, detail=self.detail)


class DomainValueError(AppError, ValueError):
    """Structured domain validation error compatible with `except ValueError`."""


class DomainNotFoundError(AppError, ValueError):
    """Structured domain resource-not-found error (HTTP 404 by default)."""

    def __init__(
        self,
        error_code: str,
        status_code: int = 404,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(error_code, status_code=status_code, params=params, detail=detail, headers=headers)


class DomainKeyError(AppError, KeyError):
    """Structured missing-key/resource error compatible with `except KeyError`."""

    def __init__(
        self,
        error_code: str,
        status_code: int = 404,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(error_code, status_code=status_code, params=params, detail=detail, headers=headers)


class DomainTypeError(AppError, TypeError):
    """Structured domain type validation error compatible with `except TypeError`."""


class DomainRuntimeError(AppError, RuntimeError):
    """Structured domain runtime error compatible with `except RuntimeError`."""

    def __init__(
        self,
        error_code: str,
        status_code: int = 500,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(error_code, status_code=status_code, params=params, detail=detail, headers=headers)


class DomainOSError(AppError, OSError):
    """Structured OS-level domain error compatible with `except OSError`."""

    def __new__(cls, error_code: str = "ERR_INTERNAL", *args, **kwargs):
        msg = kwargs.get("detail") or error_code or "ERR_INTERNAL"
        return OSError.__new__(cls, str(msg))

    def __init__(
        self,
        error_code: str = "ERR_INTERNAL",
        status_code: int = 500,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_INTERNAL", detail=detail)
        AppError.__init__(self, code, status_code=status_code, params=params, detail=det, headers=headers)
