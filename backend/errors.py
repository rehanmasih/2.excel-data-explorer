"""Application errors. Each carries the HTTP status the API should return."""
from __future__ import annotations


class AppError(Exception):
    status = 500
    code = "error"


class ValidationError(AppError, ValueError):
    status, code = 400, "validation_error"


class AuthError(AppError):
    status, code = 401, "unauthorized"


class PermissionDenied(AppError):
    status, code = 403, "forbidden"


class PasswordChangeRequired(PermissionDenied):
    code = "password_change_required"


class NotFoundError(AppError, LookupError):
    status, code = 404, "not_found"


class ConflictError(AppError):
    status, code = 409, "conflict"


class RateLimited(AppError):
    status, code = 429, "rate_limited"


class StorageError(AppError):
    status, code = 503, "storage_unavailable"
