"""Use-case errors; the API turns them into 404, 409 and 422 responses."""


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    """The request doesn't fit the current state (e.g. replying to a finished check)."""


class InvalidInput(ValueError):
    pass


class LimitReached(PermissionError):
    """The learner's plan doesn't allow this (e.g. more maps); the message says why."""
