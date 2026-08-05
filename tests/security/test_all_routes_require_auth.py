"""RBAC/security contract test (SPEC §19.11/§25.3, Plan CRA-P7-04):
every route must carry an authentication dependency — enumerated
programmatically from the live `app`, not hand-maintained, so a new
route can't silently ship unauthenticated.

`app.routes` wraps each `include_router()` call in an opaque
`_IncludedRouter` rather than flattening its routes directly (this
FastAPI version's routing internals) — `_all_api_routes` below
unwraps those via `.original_router.routes` to recover the full,
flat list of `APIRoute`s Plan CRA-P7-04's acceptance check needs
("every mutating route... test enumerates all routes").
"""

from fastapi.routing import APIRoute

from app.main import app

# Routes with a deliberately different (non-JWT) auth mechanism, or none
# at all by design — anything not in this set must carry
# `get_current_user`.
_NO_JWT_AUTH_EXPECTED = {
    ("GET", "/health"),  # process liveness probe (SPEC §15.4) — public
    ("GET", "/health/ready"),  # dependency-readiness probe — public
    # Authenticated via HMAC-SHA256 webhook signature verification
    # (`_verify_signature`, checked in the handler body) instead of a
    # user JWT — GitHub is the caller, not a logged-in user. Covered
    # separately by tests/api/test_github_webhook.py's
    # `test_invalid_signature_returns_401_and_logs_security_event`.
    ("POST", "/webhooks/github"),
}


def _all_api_routes() -> list[APIRoute]:
    routes: list[APIRoute] = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            routes.append(route)
        elif hasattr(route, "original_router"):
            routes.extend(
                r for r in route.original_router.routes if isinstance(r, APIRoute)
            )
    return routes


def _dependency_call_names(route: APIRoute) -> set[str]:
    return {d.call.__name__ for d in route.dependant.dependencies if d.call is not None}


def test_route_enumeration_finds_every_registered_route() -> None:
    # Guards the helper itself: if this drops to a suspiciously small
    # number, `_all_api_routes` has silently stopped unwrapping
    # `_IncludedRouter`s (e.g. after a FastAPI upgrade renames the
    # attribute) and every other test in this file would be vacuously
    # checking almost nothing.
    assert len(_all_api_routes()) >= 15


def test_every_route_has_authentication_except_documented_exceptions() -> None:
    failures = []
    for route in _all_api_routes():
        has_jwt_auth = "get_current_user" in _dependency_call_names(route)
        for method in sorted(route.methods or ()):
            if (method, route.path) in _NO_JWT_AUTH_EXPECTED:
                continue
            if not has_jwt_auth:
                failures.append(f"{method} {route.path}")

    assert (
        not failures
    ), f"routes missing get_current_user (or a documented exception): {failures}"


def test_every_mutating_route_has_an_auth_dependency() -> None:
    """Plan CRA-P7-04's literal acceptance check: every POST/PUT/DELETE
    route must carry an auth dependency. `/webhooks/github` is the one
    documented exception (HMAC signature, not a user JWT) — still
    required to authenticate, just not via `get_current_user`."""
    failures = []
    for route in _all_api_routes():
        mutating_methods = (route.methods or set()) & {"POST", "PUT", "DELETE"}
        if not mutating_methods:
            continue
        has_jwt_auth = "get_current_user" in _dependency_call_names(route)
        for method in mutating_methods:
            is_documented_exception = (method, route.path) in _NO_JWT_AUTH_EXPECTED
            if not has_jwt_auth and not is_documented_exception:
                failures.append(f"{method} {route.path}")

    assert not failures, f"mutating routes missing an auth dependency: {failures}"
