"""Structured English error codes and application exception base for KnowWeave."""
from __future__ import annotations

from typing import Any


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

    def to_payload(self) -> dict[str, Any]:
        return error_payload(self.error_code, self.params, detail=self.detail)
