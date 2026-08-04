from typing import Any

import jwt
from jwt import PyJWKClient

from app.core.exceptions import UnauthorizedError


class JWTValidator:
    """Validates externally-issued OIDC JWTs against the org identity
    provider's JWKS endpoint (SPEC §19.9) — asymmetric verification, no
    shared secret."""

    def __init__(self, jwks_url: str, audience: str) -> None:
        self._jwks_client = PyJWKClient(jwks_url)
        self._audience = audience

    def validate(self, token: str) -> dict[str, Any]:
        try:
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self._audience,
            )
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("invalid or expired token") from exc
        return claims
