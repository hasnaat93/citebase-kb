"""Response helpers shared by every route: error bodies and the response size cap.

Every JSON body is built as bytes and refuses to exceed the cap (`app.state.max_response_bytes`),
so no route can send more than the cap, whatever it returns.
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import Request, Response
from pydantic import BaseModel

from citebase.config import API_MAX_RESPONSE_BYTES
from citebase.web.models import ApiError

__all__ = ["JSON", "ErrorKind", "capped_json", "error_response", "response_cap", "unavailable"]

JSON = "application/json"
ErrorKind = Literal["not_found", "bad_request", "unavailable"]

log = logging.getLogger(__name__)


def error_response(
    status: int, error: ErrorKind, headers: dict[str, str] | None = None
) -> Response:
    body = ApiError(error=error).model_dump_json().encode()
    return Response(body, status_code=status, media_type=JSON, headers=headers)


def unavailable() -> Response:
    return error_response(503, "unavailable")


def response_cap(request: Request) -> int:
    return int(getattr(request.app.state, "max_response_bytes", API_MAX_RESPONSE_BYTES))


def capped_json(request: Request, model: BaseModel, status: int = 200) -> Response:
    """Serialise a model. Callers shorten first; this is the last guard, so a body over the cap
    is never sent (a 503 goes out instead and the size is logged)."""
    body = model.model_dump_json().encode()
    if len(body) > response_cap(request):
        log.error("response of %s bytes exceeded the cap after truncation", len(body))
        return unavailable()
    return Response(body, status_code=status, media_type=JSON)
