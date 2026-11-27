from fastapi import FastAPI, Request
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.observability import add_http_metrics, metrics_lifespan

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

app = FastAPI(
    title="StaffNest API",
    description="Backend API for StaffNest (FastAPI)",
    version="0.1.0",
    lifespan=metrics_lifespan,
)

app.include_router(api_router)
add_http_metrics(app)


@app.exception_handler(Exception)
async def internal_server_error(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": "Error interno del servidor"},
        headers=SECURITY_HEADERS,
    )


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    return response
