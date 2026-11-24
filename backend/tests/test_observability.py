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


def test_metodos_http_no_conocidos_se_agrupan_en_other():
    with TestClient(app) as client:
        response = client.request("UNSUPPORTED_CUSTOM_METHOD", "/api/v1/ping")

    assert response.status_code == 405
    # No utilizar el método arbitrario como etiqueta: cardinalidad acotada.
    metric = next(
        metric
        for metric in REGISTRY.collect()
        if metric.name == "staffnest_http_requests"
    )
    labels = [sample.labels for sample in metric.samples]
    assert any(label["method"] == "OTHER" for label in labels)
    assert not any(
        label["method"] == "UNSUPPORTED_CUSTOM_METHOD" for label in labels
    )


def test_metrics_lifespan_cierra_servidor_y_thread(monkeypatch):
    from app import observability

    events = []

    class FakeServer:
        def shutdown(self):
            events.append("shutdown")

        def server_close(self):
            events.append("server_close")

    class FakeThread:
        def join(self, timeout=None):
            events.append(("join", timeout))

    def fake_start_http_server(*, port, addr):
        assert port == 9000
        assert addr == "0.0.0.0"
        events.append("start")
        return FakeServer(), FakeThread()

    monkeypatch.setenv("ENABLE_PROMETHEUS_METRICS", "true")
    monkeypatch.setattr(observability, "start_http_server", fake_start_http_server)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    assert events == ["start", "shutdown", "server_close", ("join", 5)]
