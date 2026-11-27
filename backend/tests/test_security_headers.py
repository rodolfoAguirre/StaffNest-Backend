import pytest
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
