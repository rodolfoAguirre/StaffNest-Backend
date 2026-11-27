from fastapi import FastAPI, Request

from app.api.router import api_router
from app.observability import add_http_metrics, metrics_lifespan

app = FastAPI(
    title="StaffNest API",
    description="Backend API for StaffNest (FastAPI)",
    version="0.1.0",
    lifespan=metrics_lifespan,
)

app.include_router(api_router)
add_http_metrics(app)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
