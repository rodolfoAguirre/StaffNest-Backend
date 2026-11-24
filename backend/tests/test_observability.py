from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app.main import app


def test_ping_produces_metrica_http():
    with TestClient(app) as client:
        response = client.get("/api/v1/ping")

    assert response.status_code == 200
    assert response.json() == {"message": "pong"}

    count = REGISTRY.get_sample_value(
        "staffnest_http_requests_total",
        {"method": "GET", "route": "/api/v1/ping", "status": "200"},
    )
    assert count is not None and count >= 1


def test_health_sigue_funcionando():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
