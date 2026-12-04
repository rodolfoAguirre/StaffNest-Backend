from fastapi import APIRouter

from app.api.routes.movil import router as movil_router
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
from app.api.routes.gestionOperativa.solicitudes import router as solicitudes_router
from app.api.routes.gestionOperativa.incidentes import router as incidentes_router
from app.api.routes.gestionOperativa.bitacoras import router as bitacoras_router
from app.api.routes.gestionOperativa.reporte_relevo import router as reporte_relevo_router
from app.api.routes.presidencia.panel import router as presidencia_panel_router
from app.api.routes.presidencia.estadisticas_asistencia import router as presidencia_asistencia_router
from app.api.routes.presidencia.personal import router as presidencia_personal_router
from app.api.routes.presidencia.reportes import router as presidencia_reportes_router
from app.api.routes.presidencia.auditoria import router as presidencia_auditoria_router

from app.api.routes.tareas.task_templates import router as task_templates_router

from app.api.routes.tareas.task_set_templates import router as task_set_templates_router

from app.api.routes.tareas.daily_task_sets import router as daily_task_sets_router

from app.api.routes.tareas.asistencia_tasks import router as asistencia_tasks_router

from app.api.routes.tareas.tasks import router as tasks_router

api_router = APIRouter()

api_router.include_router(movil_router)

api_router.include_router(tasks_router)

api_router.include_router(asistencia_tasks_router)

api_router.include_router(daily_task_sets_router)

api_router.include_router(task_set_templates_router)

api_router.include_router(task_templates_router)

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

api_router.include_router(solicitudes_router)

api_router.include_router(incidentes_router)

api_router.include_router(bitacoras_router)

api_router.include_router(reporte_relevo_router)

api_router.include_router(presidencia_panel_router)

api_router.include_router(presidencia_asistencia_router)

api_router.include_router(presidencia_personal_router)

api_router.include_router(presidencia_reportes_router)

api_router.include_router(presidencia_auditoria_router)

@api_router.get("/api/v1/ping", tags=["Pruebas"])
def ping() -> dict[str, str]:
    return {"message": "pong"}
