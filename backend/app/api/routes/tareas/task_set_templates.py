from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.routes.tareas.task_templates import autorizar_plantillas
from app.dependencias import Db, UsuarioActual
from app.models.tareas import (
    TaskSetTemplate,
    TaskSetTemplateTaskTemplate,
    TaskTemplate,
    TipoTaskSetTemplate,
)


router = APIRouter(
    prefix="/api/v1/task-set-templates",
    tags=["Conjuntos de plantillas de tareas"],
)


class TaskSetTemplateLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    descripcion: str | None
    tipo: TipoTaskSetTemplate


class MiembroLectura(BaseModel):
    task_template_id: int
    nombre: str
    descripcion: str | None
    orden: int


class TaskSetTemplateDetalle(TaskSetTemplateLectura):
    miembros: list[MiembroLectura]


@router.get("", response_model=list[TaskSetTemplateLectura])
def listar_task_set_templates(usuario: UsuarioActual, db: Db):
    autorizar_plantillas(db, usuario, "task_set_template.ver")
    return db.scalars(
        select(TaskSetTemplate)
        .where(TaskSetTemplate.estancia_id == usuario.estancia_id)
        .order_by(TaskSetTemplate.nombre, TaskSetTemplate.id)
    ).all()


@router.get("/{id}", response_model=TaskSetTemplateDetalle)
def obtener_task_set_template(
    id: int, usuario: UsuarioActual, db: Db
) -> TaskSetTemplateDetalle:
    autorizar_plantillas(db, usuario, "task_set_template.ver")
    conjunto = db.scalar(
        select(TaskSetTemplate)
        .where(
            TaskSetTemplate.id == id,
            TaskSetTemplate.estancia_id == usuario.estancia_id,
        )
    )
    if conjunto is None:
        raise HTTPException(404, "Conjunto de plantillas no encontrado")

    miembros = db.execute(
        select(
            TaskTemplate.id.label("task_template_id"),
            TaskTemplate.nombre,
            TaskTemplate.descripcion,
            TaskSetTemplateTaskTemplate.orden,
        )
        .join(
            TaskSetTemplateTaskTemplate,
            TaskSetTemplateTaskTemplate.task_template_id == TaskTemplate.id,
        )
        .where(
            TaskSetTemplateTaskTemplate.task_set_template_id == conjunto.id,
            TaskTemplate.estancia_id == usuario.estancia_id,
        )
        .order_by(TaskSetTemplateTaskTemplate.orden, TaskTemplate.id)
    ).mappings().all()
    return TaskSetTemplateDetalle(
        **TaskSetTemplateLectura.model_validate(conjunto).model_dump(),
        miembros=[MiembroLectura.model_validate(miembro) for miembro in miembros],
    )
