"""Typed failures; adapters must not expose credentials or driver errors."""


class Unauthorized(Exception):
    pass


class AuthenticationUnavailable(Exception):
    pass


class PersistenceUnavailable(Exception):
    pass


class DocumentNotFound(Exception):
    pass
