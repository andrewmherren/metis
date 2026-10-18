"""Use-case errors, each with an ErrorCode (app/errors.py); the API maps the class to a
status (404, 409, 422, 403) and the code to wording."""

from app.errors import AppError


class NotFound(AppError):
    pass


class Conflict(AppError):
    """The request doesn't fit the current state (e.g. replying to a finished check)."""


class InvalidInput(AppError):
    pass


class LimitReached(AppError):
    """The learner's plan doesn't allow this (e.g. more maps)."""
