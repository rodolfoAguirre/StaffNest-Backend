from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, select

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.api.routes.tareas.daily_task_sets import TareaDiariaAlta, TareaDiariaLectura
from app.api.routes.tareas.task_templates import autorizar_plantillas
from app.dependencias import Db, UsuarioActual
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.tareas import DailyTaskSet, Task
from app.models.asistencia import Asistencia
from app.models.usuario import Rol


router = APIRouter(prefix="/api/v1/tasks", tags=["Tareas"])


class TaskAlta(TareaDiariaAlta):
    daily_task_set_id: Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]


class TaskLectura(TareaDiariaLectura):
    daily_task_set_id: int


@router.post("", response_model=TaskLectura, status_code=201)
def crear_task(datos: TaskAlta, usuario: UsuarioActual, db: Db) -> TaskLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "task.crear")
    conjunto = db.scalar(
        select(DailyTaskSet)
        .where(
            DailyTaskSet.id == datos.daily_task_set_id,
            DailyTaskSet.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if conjunto is None:
        raise HTTPException(404, "Conjunto diario no encontrado")
    ultimo_orden = db.scalar(
        select(func.max(Task.orden)).where(Task.daily_task_set_id == conjunto.id)
    ) or 0
    if ultimo_orden >= 2_147_483_647:
        raise HTTPException(409, "No hay posiciones disponibles en el conjunto")
    tarea = Task(
        **datos.model_dump(),
        asistencia_id=None,
        task_template_id=None,
        sala_id=None,
        orden=ultimo_orden + 1,
        completado=False,
    )
    db.add(tarea)
    db.flush()
    respuesta = TaskLectura.model_validate(tarea)
    db.add(Auditoria(
        actor_usuario_id=actor.id,
        actor_identificador=actor.correo,
        operacion=OperacionAuditoria.insert,
        tabla=Task.__tablename__,
        clave_registro={"id": tarea.id},
        ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
        valores_anteriores=None,
        valores_nuevos={**respuesta.model_dump(mode="json"), "asistencia_id": None},
        request_id=str(uuid4()),
    ))
    db.commit()
    return respuesta


@router.delete("/{id}", status_code=204)
def eliminar_task(id: int, usuario: UsuarioActual, db: Db) -> Response:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_plantillas(db, actor, "task.eliminar")
    # Bloquea primero el conjunto, igual que POST /tasks y PATCH del conjunto.
    conjunto = db.scalar(
        select(DailyTaskSet)
        .where(
            DailyTaskSet.id == select(Task.daily_task_set_id)
            .where(Task.id == id, Task.asistencia_id.is_(None)).scalar_subquery(),
            DailyTaskSet.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if conjunto is None:
        raise HTTPException(404, "Tarea de conjunto diario no encontrada")
    tareas = list(db.scalars(
        select(Task)
        .where(Task.daily_task_set_id == conjunto.id)
        .order_by(Task.orden, Task.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all())
    tarea = next((t for t in tareas if t.id == id), None)
    if tarea is None:
        raise HTTPException(404, "Tarea de conjunto diario no encontrada")

    request_id = str(uuid4())

    def datos(t):
        return {**TaskLectura.model_validate(t).model_dump(mode="json"), "asistencia_id": None}

    def auditar(t, operacion, anterior, nuevo):
        db.add(Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=operacion,
            tabla=Task.__tablename__,
            clave_registro={"id": t.id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_anteriores=anterior,
            valores_nuevos=nuevo,
            request_id=request_id,
        ))

    auditar(tarea, OperacionAuditoria.delete, datos(tarea), None)
    db.delete(tarea)
    for orden, restante in enumerate((t for t in tareas if t.id != id), start=1):
        if restante.orden != orden:
            anterior = datos(restante)
            restante.orden = orden
            auditar(restante, OperacionAuditoria.update, anterior, datos(restante))
    db.commit()
    return Response(status_code=204)


class TaskCompletadoEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completado: StrictBool


class TaskCompletadoLectura(TareaDiariaLectura):
    daily_task_set_id: int | None
    asistencia_id: int | None


@router.patch("/{id}/completado", response_model=TaskCompletadoLectura)
def cambiar_task_completado(
    id: int, datos: TaskCompletadoEdicion, usuario: UsuarioActual, db: Db
) -> TaskCompletadoLectura:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol not in (Rol.responsable, Rol.asistente, Rol.empleado):
        raise HTTPException(403, "Sin permiso para cambiar el estado de tareas")

    # El padre determina la estancia; no se confía en datos enviados por el cliente.
    conjunto = db.scalar(
        select(DailyTaskSet)
        .where(
            DailyTaskSet.id == select(Task.daily_task_set_id)
            .where(Task.id == id).scalar_subquery(),
            DailyTaskSet.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    asistencia = None
    if conjunto is None:
        asistencia = db.scalar(
            select(Asistencia)
            .where(
                Asistencia.id == select(Task.asistencia_id)
                .where(Task.id == id).scalar_subquery(),
                Asistencia.estancia_id == actor.estancia_id,
            )
            .with_for_update()
        )
    if conjunto is None and asistencia is None:
        raise HTTPException(404, "Tarea no encontrada")

    consulta = select(Task).where(Task.id == id)
    if conjunto is not None:
        consulta = consulta.where(Task.daily_task_set_id == conjunto.id)
    else:
        consulta = consulta.where(Task.asistencia_id == asistencia.id)
    tarea = db.scalar(
        consulta.with_for_update().execution_options(populate_existing=True)
    )
    if tarea is None:
        raise HTTPException(404, "Tarea no encontrada")

    anterior = tarea.completado
    tarea.completado = datos.completado
    respuesta = TaskCompletadoLectura.model_validate(tarea)
    if anterior != tarea.completado:
        db.add(Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=OperacionAuditoria.update,
            tabla=Task.__tablename__,
            clave_registro={"id": tarea.id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_anteriores={"completado": anterior},
            valores_nuevos={"completado": tarea.completado},
            request_id=str(uuid4()),
        ))
    db.commit()
    return respuesta
