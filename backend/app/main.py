from fastapi import FastAPI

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
