from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.routes.tareas.task_templates import autorizar_plantillas
from app.dependencias import Db, UsuarioActual
from app.models.tareas import DailyTaskSet, Task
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
