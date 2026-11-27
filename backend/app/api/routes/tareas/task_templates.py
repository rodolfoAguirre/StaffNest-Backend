from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.models.auditoria import Auditoria, OperacionAuditoria

from app.dependencias import Db, UsuarioActual
from app.models.permiso import Permiso
from app.models.tareas import TaskTemplate
from app.models.usuario import Rol, Usuario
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


class TaskTemplateAlta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=150),
    ]
    descripcion: str | None = None


def autorizar_plantillas(db: Db, usuario: Usuario, clave: str) -> None:
    if usuario.estancia_id is None:
        raise HTTPException(403, "Se requiere una estancia asignada")
    if usuario.rol == Rol.responsable:
        return
    if usuario.rol == Rol.asistente:
        permiso = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == usuario.id,
                Permiso.clave == clave,
            )
        )
        if permiso is not None:
            return
    raise HTTPException(403, "Sin permiso para esta operación")


@router.get("", response_model=list[TaskTemplateLectura])
def listar_task_templates(usuario: UsuarioActual, db: Db):
    autorizar_plantillas(db, usuario, "task_template.ver")
    return db.scalars(
        select(TaskTemplate)
        .where(TaskTemplate.estancia_id == usuario.estancia_id)
        .order_by(TaskTemplate.nombre, TaskTemplate.id)
    ).all()


@router.post("", response_model=TaskTemplateLectura, status_code=201)
def crear_task_template(
    datos: TaskTemplateAlta, usuario: UsuarioActual, db: Db
) -> TaskTemplateLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "task_template.crear")
    plantilla = TaskTemplate(estancia_id=actor.estancia_id, **datos.model_dump())
    try:
        db.add(plantilla)
        db.flush()
        respuesta = TaskTemplateLectura.model_validate(plantilla)
        db.add(Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=OperacionAuditoria.insert,
            tabla=TaskTemplate.__tablename__,
            clave_registro={"id": plantilla.id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_anteriores=None,
            valores_nuevos={
                **respuesta.model_dump(mode="json"),
                "estancia_id": actor.estancia_id,
            },
            request_id=str(uuid4()),
        ))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        codigo = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if codigo == "23505":
            raise HTTPException(409, "Ya existe una plantilla con ese nombre") from exc
        raise
    return respuesta
