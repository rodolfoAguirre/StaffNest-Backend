from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import func, select

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.api.routes.tareas.daily_task_sets import TareaDiariaAlta, TareaDiariaLectura
from app.api.routes.tareas.task_templates import autorizar_plantillas
from app.dependencias import Db, UsuarioActual
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.tareas import DailyTaskSet, Task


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
