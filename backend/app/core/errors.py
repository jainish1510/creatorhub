from __future__ import annotations


class AppError(Exception):
    """An error that is safe to show to the user."""

    def __init__(self, message: str, status: int = 400, code: str = "error", details: dict | None = None):
        super().__init__(message)
        self.message, self.status, self.code, self.details = message, status, code, details or {}


class NotFound(AppError):
    def __init__(self, what: str = "Item"):
        super().__init__(f"{what} not found", 404, "not_found")


class ModelMissing(AppError):
    """A feature needs a model or engine that is not installed."""

    def __init__(self, message: str, kind: str, install_hint: str = ""):
        super().__init__(message, 409, "model_missing", {"kind": kind, "install_hint": install_hint})


class InsufficientResources(AppError):
    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message, 409, "insufficient_resources", details)


class Cancelled(Exception):
    pass
