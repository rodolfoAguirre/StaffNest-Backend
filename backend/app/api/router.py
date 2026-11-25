from fastapi import APIRouter

from app.api.routes.health import router as health_router
from app.api.routes.acceso.sesiones import router as sesiones_router
from app.api.routes.acceso.usuarios import router as usuarios_router
from app.api.routes.acceso.permisos import router as permisos_router
from app.api.routes.estancias.catalogos import router as catalogos_router
from app.api.routes.estancias.estancias import router as estancias_router
from app.api.routes.estancias.salas import router as salas_router
from app.api.routes.asistencias.turno_template import router as turno_router
from app.api.routes.asistencias.asistencias import router as asistencias_router
from app.api.routes.asistencias.ausencias import router as ausencias_router
from app.api.routes.asistencias.marcas import router as marcas_router

api_router = APIRouter()

api_router.include_router(health_router)

api_router.include_router(sesiones_router)

api_router.include_router(usuarios_router)

api_router.include_router(permisos_router)

api_router.include_router(catalogos_router)

api_router.include_router(estancias_router)

api_router.include_router(salas_router)

api_router.include_router(turno_router)

api_router.include_router(asistencias_router)

api_router.include_router(ausencias_router)

api_router.include_router(marcas_router)

@api_router.get("/api/v1/ping", tags=["Pruebas"])
def ping() -> dict[str, str]:
    return {"message": "pong"}
