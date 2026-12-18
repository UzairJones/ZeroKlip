"""Domain errors. The API turns these into JSON {"detail": ...} responses."""


class DomainError(Exception):
    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(DomainError):
    status_code = 404


class Conflict(DomainError):
    status_code = 409


class Forbidden(DomainError):
    status_code = 403


class Invalid(DomainError):
    status_code = 422


def require(condition: bool, message: str, error: type[DomainError] = Invalid) -> None:
    if not condition:
        raise error(message)
