"""Ошибки сервиса; routes превращает их в HTTP-ответы."""


class ServiceError(Exception):
    status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ValidationError(ServiceError):
    status = 400


class NotFoundError(ServiceError):
    status = 404


class GoneError(ServiceError):
    status = 410
