"""Métricas HTTP con etiquetas de baja cardinalidad y sin datos personales."""

import os
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI, Request
from prometheus_client import Counter, Histogram, start_http_server

HTTP_REQUESTS = Counter(
    "staffnest_http_requests_total",
    "Peticiones HTTP a StaffNest (sin query strings ni identificadores de usuario)",
    ["method", "route", "status"],
)
HTTP_DURATION = Histogram(
    "staffnest_http_request_duration_seconds",
    "Duración HTTP de StaffNest en segundos",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)


KNOWN_HTTP_METHODS = frozenset(
    {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "CONNECT", "TRACE"}
)


@asynccontextmanager
async def metrics_lifespan(_app: FastAPI):
    # El puerto 9000 solo se usa dentro de Docker; no publicarlo ni tunelarlo.
    server = thread = None
    if os.getenv("ENABLE_PROMETHEUS_METRICS", "false").lower() in {
        "1", "true", "yes",
    }:
        server, thread = start_http_server(port=9000, addr="0.0.0.0")
    try:
        yield
    finally:
        # Cerrar también el thread evita ocupar el puerto en sucesivos lifespans.
        if server is not None:
            try:
                server.shutdown()
            finally:
                server.server_close()
                thread.join(timeout=5)


def add_http_metrics(app: FastAPI) -> None:
    @app.middleware("http")
    async def record_metrics(request: Request, call_next):
        started = perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            # Nunca usar request.url/path crudos: IDs y query strings disparan
            # la cardinalidad y pueden filtrar información a Prometheus.
            route_label = getattr(route, "path", None) or "__unmatched__"
            if route_label != "/health":
                requested_method = request.method.upper()
                method = (
                    requested_method
                    if requested_method in KNOWN_HTTP_METHODS
                    else "OTHER"
                )
                HTTP_REQUESTS.labels(method, route_label, str(status_code)).inc()
                HTTP_DURATION.labels(method, route_label).observe(
                    perf_counter() - started
                )
