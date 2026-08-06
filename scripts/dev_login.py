"""Manual-testing helper — NOT part of the product, NOT for production
use. There is no real OIDC identity provider in this environment
(SPEC §19.9 expects one), so `app/security/auth.py`'s real RS256/JWKS
validation has nothing to validate against out of the box. This script
stands in for that IdP for local manual testing only:

1. Generates (once — reused on subsequent runs so already-issued tokens
   keep working) a throwaway RSA keypair under `scripts/dev_auth/`
   (git-ignored) and writes it out as a JWKS document.
2. `docker-compose.yml`'s `dev-jwks` service (added alongside this
   script) serves that JWKS document to the `api` container at
   `http://dev-jwks:8899/jwks.json` — already wired into `api`'s
   `CRA_SECURITY__JWKS_URL` override, so no manual .env edit is needed.
3. Mints a JWT signed with that same key, with the `aud` claim set to
   whatever `CRA_SECURITY__AUDIENCE` already is (read from the real
   Settings model, not duplicated here) so it validates immediately.

Usage: uv run python scripts/dev_login.py [--sub dev-user-1] [--email ...] [--name ...]
"""

import argparse
import json
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from app.config.settings import get_settings

_DEV_AUTH_DIR = Path(__file__).parent / "dev_auth"
_PRIVATE_KEY_PATH = _DEV_AUTH_DIR / "private_key.pem"
_JWKS_PATH = _DEV_AUTH_DIR / "jwks.json"
_KID = "dev-1"


def _load_or_generate_key() -> rsa.RSAPrivateKey:
    _DEV_AUTH_DIR.mkdir(exist_ok=True)
    if _PRIVATE_KEY_PATH.exists():
        return serialization.load_pem_private_key(
            _PRIVATE_KEY_PATH.read_bytes(), password=None
        )  # type: ignore[return-value]

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _PRIVATE_KEY_PATH.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )

    jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid=_KID, alg="RS256", use="sig")
    _JWKS_PATH.write_text(json.dumps({"keys": [jwk]}, indent=2), encoding="utf-8")
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sub", default="dev-user-1")
    parser.add_argument("--email", default="dev@example.com")
    parser.add_argument("--name", default="Dev User")
    parser.add_argument("--ttl-hours", type=int, default=24)
    args = parser.parse_args()

    key = _load_or_generate_key()
    audience = get_settings().security.audience

    now = int(time.time())
    token = jwt.encode(
        {
            "sub": args.sub,
            "email": args.email,
            "name": args.name,
            "aud": audience,
            "iat": now,
            "exp": now + args.ttl_hours * 3600,
        },
        key,
        algorithm="RS256",
        headers={"kid": _KID},
    )

    print(
        f"Bearer token (sub={args.sub}, aud={audience!r}, valid {args.ttl_hours}h):\n"
    )
    print(token)
    print(
        "\n--- Frontend ---\n"
        "Open http://localhost:5173, open devtools console, run:\n"
        f'  localStorage.setItem("cra_auth_token", "{token}")\n'
        "then reload the page.\n"
    )
    print(
        "--- API (curl) ---\n"
        f'  curl -H "Authorization: Bearer {token}" '
        "http://localhost:8000/api/v1/repositories\n"
    )
    sql = (
        f'UPDATE \\"user\\" SET is_platform_admin = true '
        f"WHERE sso_subject = '{args.sub}';"
    )
    print(
        "--- First call auto-creates your user row (get_or_create_by_sso_subject). "
        "---\n"
        "--- To unlock every route (platform admin), after making one authenticated\n"
        "--- call above, run:\n"
        "  docker exec -it code_review_agent_code-postgres-1 "
        f'psql -U cra -d cra -c "{sql}"\n'
    )


if __name__ == "__main__":
    main()
