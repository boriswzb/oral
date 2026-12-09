"""Per-request context (which student is making this request)."""

from __future__ import annotations

import contextvars

current_uid: contextvars.ContextVar[str] = contextvars.ContextVar("current_uid", default="")
current_name: contextvars.ContextVar[str] = contextvars.ContextVar("current_name", default="")
