from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.routes.tareas.task_templates import autorizar_plantillas
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia
from app.models.tareas import Task
from app.models.usuario import Rol


router = APIRouter(prefix="/api/v1/asistencias", tags=["Tareas de asistencias"])


class TareaAsistenciaLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asistencia_id: int
    task_template_id: int | None
    sala_id: int | None
    nombre: str
    descripcion: str | None
    orden: int
    completado: bool


@router.get("/{id}/tasks", response_model=list[TareaAsistenciaLectura])
def listar_tareas_asistencia(id: int, usuario: UsuarioActual, db: Db):
    consulta = select(Asistencia.id).where(Asistencia.id == id)
    if usuario.rol == Rol.empleado:
        consulta = consulta.where(Asistencia.usuario_id == usuario.id)
    elif usuario.rol in (Rol.responsable, Rol.asistente):
        autorizar_plantillas(db, usuario, "asistencias_tasks.ver")
        consulta = consulta.where(Asistencia.estancia_id == usuario.estancia_id)
    elif usuario.rol != Rol.presidente:
        raise HTTPException(403, "Sin permiso para consultar tareas de asistencias")

    if db.scalar(consulta) is None:
        raise HTTPException(404, "Asistencia no encontrada")
    return db.scalars(
        select(Task)
        .where(Task.asistencia_id == id)
        .order_by(Task.orden, Task.id)
    ).all()
