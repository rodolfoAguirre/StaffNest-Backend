from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.dependencias import Db, UsuarioActual
from app.models.permiso import Permiso
from app.models.tareas import TaskTemplate
from app.models.usuario import Rol
from app.models.usuario_permiso import UsuarioPermiso


router = APIRouter(
    prefix="/api/v1/task-templates",
    tags=["Plantillas de tareas"],
)


class TaskTemplateLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    descripcion: str | None


@router.get("", response_model=list[TaskTemplateLectura])
def listar_task_templates(usuario: UsuarioActual, db: Db):
    if usuario.estancia_id is None:
        raise HTTPException(403, "Se requiere una estancia asignada")

    if usuario.rol == Rol.asistente:
        permiso = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == usuario.id,
                Permiso.clave == "task_template.ver",
            )
        )
        if permiso is None:
            raise HTTPException(403, "Sin permiso para consultar plantillas")
    elif usuario.rol != Rol.responsable:
        raise HTTPException(403, "Sin permiso para consultar plantillas")

    return db.scalars(
        select(TaskTemplate)
        .where(TaskTemplate.estancia_id == usuario.estancia_id)
        .order_by(TaskTemplate.nombre, TaskTemplate.id)
    ).all()
