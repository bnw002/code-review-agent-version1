from fastapi.testclient import TestClient

from app.main import app


def test_lifespan_wires_real_collaborators_and_health_check_succeeds() -> None:
    """Every other API test constructs `TestClient(app)` directly (never
    as a context manager), so `lifespan` never runs in the suite —
    dependency_overrides alone make the routes work. This is the one
    test that actually triggers `lifespan` (arq pool, GitHub integration,
    Redis-backed event publisher), the sequence previously verified only
    by manually running `docker compose up` for the api container."""
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
