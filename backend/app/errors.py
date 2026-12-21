"""Structured English error codes and application exception base for KnowWeave."""
from __future__ import annotations

from typing import Any, NoReturn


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


def notice_payload(
    notice_code: str,
    params: dict[str, Any] | None = None,
    *,
    message: str | None = None,
    event_type: str = "notice",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a canonical structured SSE notice/status event payload with zero hardcoded prose."""
    code = str(notice_code or "ERR_UNKNOWN").strip() or "ERR_UNKNOWN"
    clean_params = dict(params) if params is not None else {}
    out: dict[str, Any] = {
        "type": event_type,
        "notice_code": code,
        "params": clean_params,
        "message": message if message is not None else code,
    }
    if extra:
        out.update(extra)
    return out


def reraise_app_error(
    exc: Exception,
    *,
    status_code: int | None = None,
    default_code: str = "ERR_INVALID_REQUEST",
    default_status: int = 400,
) -> NoReturn:
    """Re-raise an AppError preserving error_code/params, or wrap a plain exception into AppError."""
    if isinstance(exc, AppError):
        if status_code is not None and exc.status_code != status_code:
            raise AppError(
                exc.error_code,
                status_code=status_code,
                params=exc.params,
                detail=exc.detail,
                headers=exc.headers,
            ) from None
        raise exc
    raw = str(exc).strip()
    code, det = coerce_error_code(raw, default_code, detail=raw or default_code)
    params = {"reason": raw} if (raw and code == default_code and not raw.startswith("ERR_")) else {}
    raise AppError(code, status_code=status_code if status_code is not None else default_status, params=params, detail=det) from None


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

    _default_code: str = "ERR_INTERNAL"
    _default_status: int = 500

    def __new__(cls, error_code: str | None = None, *args, **kwargs):
        msg = kwargs.get("detail") or error_code or cls._default_code
        return OSError.__new__(cls, str(msg))

    def __init__(
        self,
        error_code: str | None = None,
        status_code: int | None = None,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code or self._default_code, self._default_code, detail=detail)
        AppError.__init__(
            self,
            code,
            status_code=self._default_status if status_code is None else status_code,
            params=params,
            detail=det,
            headers=headers,
        )


class DomainPermissionError(DomainOSError, PermissionError):
    """Structured domain permission error compatible with `except PermissionError`."""

    _default_code: str = "ERR_PERMISSION_DENIED"
    _default_status: int = 403


class DomainFileNotFoundError(DomainOSError, FileNotFoundError):
    """Structured domain file-not-found error compatible with `except FileNotFoundError`."""

    _default_code: str = "ERR_FILE_NOT_FOUND"
    _default_status: int = 404


# Structured error code constants for profile summary dialogue updates
ERR_LEARN_SUMMARY_INPUT_EMPTY = "ERR_LEARN_SUMMARY_INPUT_EMPTY"
ERR_LEARN_SUMMARY_INPUT_TOO_LONG = "ERR_LEARN_SUMMARY_INPUT_TOO_LONG"
