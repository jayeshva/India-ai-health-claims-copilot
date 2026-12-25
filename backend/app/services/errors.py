"""Errors a use case raises. main.py maps them to HTTP responses ({"detail": ...} with the status), so services
never import FastAPI."""
from __future__ import annotations


class ServiceError(Exception):
    status = 400
    default = "Bad request"

    def __init__(self, detail: str | None = None):
        self.detail = detail or self.default
        super().__init__(self.detail)


class BadRequest(ServiceError):
    status, default = 400, "Bad request"


class NotFound(ServiceError):
    status, default = 404, "Not Found"


class Conflict(ServiceError):
    status, default = 409, "Conflict"


class TooLarge(ServiceError):
    status, default = 413, "Request too large"


class Unprocessable(ServiceError):
    status, default = 422, "Unprocessable"
