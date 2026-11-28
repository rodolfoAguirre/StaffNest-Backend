from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.models.auditoria import Auditoria, OperacionAuditoria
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


class TaskSetTemplateAlta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=150),
    ]
    descripcion: str | None = None
    tipo: TipoTaskSetTemplate


@router.post("", response_model=TaskSetTemplateLectura, status_code=201)
def crear_task_set_template(
    datos: TaskSetTemplateAlta, usuario: UsuarioActual, db: Db
) -> TaskSetTemplateLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "task_set_template.crear")
    conjunto = TaskSetTemplate(estancia_id=actor.estancia_id, **datos.model_dump())
    db.add(conjunto)
    db.flush()
    respuesta = TaskSetTemplateLectura.model_validate(conjunto)
    db.add(Auditoria(
        actor_usuario_id=actor.id,
        actor_identificador=actor.correo,
        operacion=OperacionAuditoria.insert,
        tabla=TaskSetTemplate.__tablename__,
        clave_registro={"id": conjunto.id},
        ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
        valores_anteriores=None,
        valores_nuevos={
            **respuesta.model_dump(mode="json"),
            "estancia_id": actor.estancia_id,
        },
        request_id=str(uuid4()),
    ))
    db.commit()
    return respuesta


class TaskSetTemplateEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=150),
    ] | None = None
    descripcion: str | None = None
    tipo: TipoTaskSetTemplate | None = None

    @model_validator(mode="after")
    def validar_cambios(self):
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo")
        for campo in ("nombre", "tipo"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} no puede ser null")
        return self


@router.patch("/{id}", response_model=TaskSetTemplateLectura)
def editar_task_set_template(
    id: int, datos: TaskSetTemplateEdicion, usuario: UsuarioActual, db: Db
) -> TaskSetTemplateLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "task_set_template.editar")
    conjunto = db.scalar(
        select(TaskSetTemplate)
        .where(
            TaskSetTemplate.id == id,
            TaskSetTemplate.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if conjunto is None:
        raise HTTPException(404, "Conjunto de plantillas no encontrado")

    anterior = TaskSetTemplateLectura.model_validate(conjunto)
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        setattr(conjunto, campo, valor)
    respuesta = TaskSetTemplateLectura.model_validate(conjunto)
    if anterior != respuesta:
        db.add(Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=OperacionAuditoria.update,
            tabla=TaskSetTemplate.__tablename__,
            clave_registro={"id": conjunto.id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_anteriores={
                **anterior.model_dump(mode="json"),
                "estancia_id": actor.estancia_id,
            },
            valores_nuevos={
                **respuesta.model_dump(mode="json"),
                "estancia_id": actor.estancia_id,
            },
            request_id=str(uuid4()),
        ))
    db.commit()
    return respuesta


@router.delete("/{id}", status_code=204)
def eliminar_task_set_template(id: int, usuario: UsuarioActual, db: Db) -> Response:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "task_set_template.eliminar")
    conjunto = db.scalar(
        select(TaskSetTemplate)
        .where(
            TaskSetTemplate.id == id,
            TaskSetTemplate.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if conjunto is None:
        raise HTTPException(404, "Conjunto de plantillas no encontrado")

    miembros = db.execute(
        select(
            TaskSetTemplateTaskTemplate.task_template_id,
            TaskSetTemplateTaskTemplate.orden,
        )
        .where(TaskSetTemplateTaskTemplate.task_set_template_id == id)
        .order_by(
            TaskSetTemplateTaskTemplate.orden,
            TaskSetTemplateTaskTemplate.task_template_id,
        )
    ).mappings().all()
    anteriores = {
        **TaskSetTemplateLectura.model_validate(conjunto).model_dump(mode="json"),
        "estancia_id": actor.estancia_id,
        "miembros": [dict(miembro) for miembro in miembros],
    }
    try:
        # Solo se eliminan asociaciones; las plantillas individuales se conservan.
        db.execute(
            delete(TaskSetTemplateTaskTemplate)
            .where(TaskSetTemplateTaskTemplate.task_set_template_id == id)
        )
        db.delete(conjunto)
        # Las referencias desde asistencias y conjuntos diarios impiden el borrado.
        db.flush()
        db.add(Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=OperacionAuditoria.delete,
            tabla=TaskSetTemplate.__tablename__,
            clave_registro={"id": id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_anteriores=anteriores,
            valores_nuevos=None,
            request_id=str(uuid4()),
        ))
        db.commit()
    except IntegrityError as exc:
        # Restaura también los miembros si el conjunto sigue en uso.
        db.rollback()
        codigo = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if codigo == "23503":
            raise HTTPException(
                409, "El conjunto tiene asistencias o conjuntos diarios asociados"
            ) from exc
        raise
    return Response(status_code=204)
