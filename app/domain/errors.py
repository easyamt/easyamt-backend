"""Typed failures; adapters must not expose credentials or driver errors."""


class Unauthorized(Exception):
    pass


class AuthenticationUnavailable(Exception):
    pass


class PersistenceUnavailable(Exception):
    pass


class DocumentNotFound(Exception):
    pass


class ProcessingError(Exception):
    """Only a stable, content-free code crosses adapter boundaries."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class UploadRejected(ProcessingError):
    def __init__(self, code: str, status: int = 422):
        self.status = status
        super().__init__(code)


class DocumentNotReady(Exception):
    pass


class InvalidAnchors(Exception):
    pass


class TaskConflict(ProcessingError):
    pass


class ChatRejected(ProcessingError):
    def __init__(self, code: str, status: int):
        self.status = status
        super().__init__(code)
