import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.parametrize(
    ("path", "status_code"),
    [
        ("/health", 200),
        ("/docs", 200),
        ("/ruta-inexistente", 404),
    ],
)
def test_security_headers(path: str, status_code: int):
    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == status_code
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.parametrize("status_code", [401, 403, 422, 500])
def test_security_headers_on_errors(monkeypatch, status_code):
    async def failing_endpoint():
        if status_code == 500:
            raise RuntimeError("Detalle privado de prueba")
        raise HTTPException(status_code, detail="Error controlado")

    route = APIRoute("/__test_error__", failing_endpoint, methods=["GET"])
    monkeypatch.setattr(app.router, "routes", [*app.router.routes, route])

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/__test_error__")

    assert response.status_code == status_code
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    detail = "Error interno del servidor" if status_code == 500 else "Error controlado"
    assert response.json() == {"detail": detail}
