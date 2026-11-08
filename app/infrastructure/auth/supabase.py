"""Supabase access-token verification through the configured project's JWKS."""
from uuid import UUID

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError

from app.domain.entities import AuthenticatedUser
from app.domain.errors import AuthenticationUnavailable, Unauthorized


class SupabaseTokenVerifier:
    def __init__(self, supabase_url: str, *, audience: str, timeout: int, cache_seconds: int):
        self.issuer = supabase_url.rstrip("/") + "/auth/v1"
        self.audience = audience
        self.keys = PyJWKClient(
            self.issuer + "/.well-known/jwks.json",
            cache_keys=False, cache_jwk_set=True, lifespan=cache_seconds, timeout=timeout,
        )

    def verify(self, token: str) -> AuthenticatedUser:
        if len(token) > 8192:
            raise Unauthorized
        try:
            header = jwt.get_unverified_header(token)
            algorithm = header.get("alg")
            kid = header.get("kid")
            # Never derive a key URL from token headers or allow HS/none fallback.
            if algorithm not in ("ES256", "RS256") or not isinstance(kid, str) or not 1 <= len(kid) <= 128:
                raise Unauthorized
            key = self.keys.get_signing_key(kid)
            if key.algorithm_name != algorithm:
                raise Unauthorized
            claims = jwt.decode(
                token, key.key, algorithms=[algorithm], issuer=self.issuer,
                audience=self.audience,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            if claims.get("role") != "authenticated":
                raise Unauthorized
            return AuthenticatedUser(id=UUID(claims["sub"]))
        except PyJWKClientConnectionError:
            raise AuthenticationUnavailable from None
        except (jwt.InvalidTokenError, PyJWKClientError, ValueError, TypeError, KeyError):
            raise Unauthorized from None
