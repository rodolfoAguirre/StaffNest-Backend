from datetime import UTC, date, datetime
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.models.auditoria import Auditoria, OperacionAuditoria

from app.api.routes.tareas.task_templates import autorizar_plantillas
from app.dependencias import Db, UsuarioActual
from app.models.tareas import (
    DailyTaskSet, Task, TaskSetTemplate, TaskSetTemplateTaskTemplate,
    TaskTemplate, TipoTaskSetTemplate,
)
from app.models.usuario import Rol


router = APIRouter(prefix="/api/v1/daily-task-sets", tags=["Conjuntos diarios"])
ZONA = ZoneInfo("America/Monterrey")


class TareaDiariaLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_template_id: int | None
    sala_id: int | None
    nombre: str
    descripcion: str | None
    orden: int
    completado: bool


class DailyTaskSetLectura(BaseModel):
    id: int
    estancia_id: int
    task_set_template_id: int | None
    fecha: date
    titulo: str | None
    texto: str | None
    tareas: list[TareaDiariaLectura]


@router.get("/", response_model=DailyTaskSetLectura, include_in_schema=False)
@router.get("", response_model=DailyTaskSetLectura)
def obtener_daily_task_set(
    usuario: UsuarioActual,
    db: Db,
    id: int | None = Query(default=None, ge=1, le=2_147_483_647),
    fecha: date | None = Query(default=None),
    estancia_id: int | None = Query(default=None, ge=1, le=2_147_483_647),
) -> DailyTaskSetLectura:
    if (id is None) == (fecha is None):
        raise HTTPException(422, "Indica exactamente uno de los parámetros: id o fecha")

    if usuario.rol == Rol.asistente:
        autorizar_plantillas(db, usuario, "daily_task_set.ver")
    elif usuario.rol not in (Rol.empleado, Rol.responsable, Rol.presidente):
        raise HTTPException(403, "Sin permiso para consultar conjuntos diarios")

    consulta = select(DailyTaskSet)
    if usuario.rol == Rol.presidente:
        if fecha is not None and estancia_id is None:
            raise HTTPException(422, "Para consultar por fecha indica estancia_id")
        if estancia_id is not None:
            consulta = consulta.where(DailyTaskSet.estancia_id == estancia_id)
    else:
        if usuario.estancia_id is None:
            raise HTTPException(403, "Se requiere una estancia asignada")
        if estancia_id is not None and estancia_id != usuario.estancia_id:
            raise HTTPException(404, "Conjunto diario no encontrado")
        consulta = consulta.where(DailyTaskSet.estancia_id == usuario.estancia_id)

    if id is not None:
        consulta = consulta.where(DailyTaskSet.id == id)
    else:
        consulta = consulta.where(DailyTaskSet.fecha == fecha)
    if usuario.rol == Rol.empleado:
        consulta = consulta.where(DailyTaskSet.fecha == datetime.now(ZONA).date())

    conjunto = db.scalar(consulta)
    if conjunto is None:
        raise HTTPException(404, "Conjunto diario no encontrado")

    tareas = db.scalars(
        select(Task)
        .where(Task.daily_task_set_id == conjunto.id)
        .order_by(Task.orden, Task.id)
    ).all()
    return DailyTaskSetLectura(
        id=conjunto.id,
        estancia_id=conjunto.estancia_id,
        task_set_template_id=conjunto.task_set_template_id,
        fecha=conjunto.fecha,
        titulo=conjunto.titulo,
        texto=conjunto.texto,
        tareas=[TareaDiariaLectura.model_validate(tarea) for tarea in tareas],
    )


class DailyTaskSetAlta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fecha: date
    task_set_template_id: Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)] | None = None
    titulo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)] | None = None
    texto: str | None = None


@router.post("", response_model=DailyTaskSetLectura, status_code=201)
def crear_daily_task_set(
    datos: DailyTaskSetAlta, usuario: UsuarioActual, db: Db
) -> DailyTaskSetLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "daily_task_set.crear")
    miembros = []
    if datos.task_set_template_id is not None:
        plantilla = db.scalar(
            select(TaskSetTemplate)
            .where(
                TaskSetTemplate.id == datos.task_set_template_id,
                TaskSetTemplate.estancia_id == actor.estancia_id,
            )
            .with_for_update()
        )
        if plantilla is None:
            raise HTTPException(404, "Conjunto de plantillas no encontrado")
        if plantilla.tipo != TipoTaskSetTemplate.general:
            raise HTTPException(422, "El conjunto diario requiere una plantilla general")
        miembros = db.execute(
            select(TaskTemplate, TaskSetTemplateTaskTemplate.orden)
            .join(
                TaskSetTemplateTaskTemplate,
                TaskSetTemplateTaskTemplate.task_template_id == TaskTemplate.id,
            )
            .where(TaskSetTemplateTaskTemplate.task_set_template_id == plantilla.id)
            .order_by(TaskSetTemplateTaskTemplate.orden, TaskTemplate.id)
        ).all()
        if any(t.estancia_id != actor.estancia_id for t, _ in miembros):
            raise HTTPException(409, "La plantilla contiene miembros de otra estancia")

    conjunto = DailyTaskSet(estancia_id=actor.estancia_id, **datos.model_dump())
    request_id = str(uuid4())
    try:
        db.add(conjunto)
        db.flush()
        tareas = []
        for plantilla_tarea, orden in miembros:
            tarea = Task(
                daily_task_set_id=conjunto.id,
                asistencia_id=None,
                task_template_id=plantilla_tarea.id,
                sala_id=None,
                nombre=plantilla_tarea.nombre,
                descripcion=plantilla_tarea.descripcion,
                orden=orden,
                completado=False,
            )
            db.add(tarea)
            tareas.append(tarea)
        db.flush()
        respuesta = DailyTaskSetLectura(
            id=conjunto.id,
            estancia_id=conjunto.estancia_id,
            task_set_template_id=conjunto.task_set_template_id,
            fecha=conjunto.fecha,
            titulo=conjunto.titulo,
            texto=conjunto.texto,
            tareas=[TareaDiariaLectura.model_validate(t) for t in tareas],
        )
        registros = [(DailyTaskSet.__tablename__, conjunto.id,
                      respuesta.model_dump(mode="json", exclude={"tareas"}))]
        for tarea in tareas:
            registros.append((Task.__tablename__, tarea.id, {
                **TareaDiariaLectura.model_validate(tarea).model_dump(mode="json"),
                "daily_task_set_id": conjunto.id,
                "asistencia_id": None,
            }))
        for tabla, registro_id, nuevos in registros:
            db.add(Auditoria(
                actor_usuario_id=actor.id,
                actor_identificador=actor.correo,
                operacion=OperacionAuditoria.insert,
                tabla=tabla,
                clave_registro={"id": registro_id},
                ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
                valores_anteriores=None,
                valores_nuevos=nuevos,
                request_id=request_id,
            ))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        codigo = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if codigo == "23505":
            raise HTTPException(409, "Ya existe un conjunto diario para esa estancia y fecha") from exc
        raise
    return respuesta
