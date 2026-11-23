from fastapi import APIRouter

from app.api.routes.health import router as health_router
from app.api.routes.acceso.sesiones import router as sesiones_router
from app.api.routes.acceso.usuarios import router as usuarios_router
from app.api.routes.acceso.permisos import router as permisos_router
api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(sesiones_router)
api_router.include_router(usuarios_router)
api_router.include_router(permisos_router)
@api_router.get("/api/v1/ping", tags=["Pruebas"])
def ping() -> dict[str, str]:
    return {"message": "pong"}
