import base64
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWK
from jwt.algorithms import RSAAlgorithm

from app.core.exceptions import UnauthorizedError
from app.security.auth import JWTValidator

_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_KEY_ID = "test-key-1"


def _make_token(*, audience: str, expired: bool = False) -> str:
    now = datetime.now(UTC)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(minutes=5)
    return jwt.encode(
        {"sub": "user-123", "email": "dev@example.com", "exp": exp, "aud": audience},
        _PRIVATE_KEY,
        algorithm="RS256",
        headers={"kid": _KEY_ID},
    )


@pytest.fixture
def validator(monkeypatch: pytest.MonkeyPatch) -> JWTValidator:
    v = JWTValidator(jwks_url="https://idp.example.com/jwks.json", audience="cra-api")
    jwk_dict = json.loads(RSAAlgorithm.to_jwk(_PRIVATE_KEY.public_key()))
    jwk_dict["kid"] = _KEY_ID
    public_jwk = PyJWK.from_json(json.dumps(jwk_dict))
    # Skip the real network call to the JWKS endpoint — substitute our own
    # locally-generated signing key, so this test exercises validate()'s
    # actual decode/claims logic without needing a live IdP.
    monkeypatch.setattr(
        v._jwks_client, "get_signing_key_from_jwt", lambda token: public_jwk
    )
    return v


def test_validate_accepts_a_well_formed_token(validator: JWTValidator) -> None:
    token = _make_token(audience="cra-api")
    claims = validator.validate(token)
    assert claims["sub"] == "user-123"


def test_validate_rejects_an_expired_token(validator: JWTValidator) -> None:
    token = _make_token(audience="cra-api", expired=True)
    with pytest.raises(UnauthorizedError):
        validator.validate(token)


def test_validate_rejects_wrong_audience(validator: JWTValidator) -> None:
    token = _make_token(audience="some-other-service")
    with pytest.raises(UnauthorizedError):
        validator.validate(token)


def test_validate_rejects_alg_none(validator: JWTValidator) -> None:
    # jwt.encode refuses alg="none" with a signing key, so craft the token
    # by hand to simulate an algorithm-confusion attack attempt.
    def _b64url(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    header = _b64url(json.dumps({"alg": "none", "typ": "JWT", "kid": _KEY_ID}).encode())
    payload = _b64url(json.dumps({"sub": "user-123", "aud": "cra-api"}).encode())
    token = f"{header}.{payload}."

    with pytest.raises(UnauthorizedError):
        validator.validate(token)
