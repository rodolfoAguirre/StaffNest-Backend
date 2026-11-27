from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select

from app.api.routes.asistencias.asistencias import ZONA, tiene_permiso
from app.api.routes.gestionOperativa.bitacoras import BitacoraLectura
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia
from app.models.bitacora import Bitacora
from app.models.estancia import Estancia
from app.models.incidente import EstatusIncidente, Incidente
from app.models.tareas import DailyTaskSet, Task
from app.models.usuario import Rol, Usuario

router = APIRouter(prefix="/api/v1/estancias", tags=["Relevo"])

EstanciaId = Annotated[int, Path(gt=0)]
AsistenciaId = Annotated[int, Query(gt=0)]


def con_utc(valor: datetime) -> datetime:
    if valor.tzinfo is None:
        return valor.replace(tzinfo=UTC)
    return valor.astimezone(UTC)


class TurnoRelevo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre_turno: str
    inicio_programado: datetime
    fin_programado: datetime

    @field_validator("inicio_programado", "fin_programado")
    @classmethod
    def devolver_utc(cls, valor: datetime) -> datetime:
        return con_utc(valor)


class IncidenteRelevo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tipo_incidente_id: int
    titulo: str
    descripcion: str
    estatus: EstatusIncidente | None
    sala_id: int | None
    creado_en: datetime

    @field_validator("creado_en")
    @classmethod
    def devolver_utc(cls, valor: datetime) -> datetime:
        return con_utc(valor)


class TareaPendienteRelevo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    descripcion: str | None
    sala_id: int | None
    orden: int
    completado: bool


class ReporteRelevo(BaseModel):
    estancia_id: int
    actual: TurnoRelevo
    origen: TurnoRelevo | None
    bitacora: BitacoraLectura | None
    incidentes: list[IncidenteRelevo]
    fecha_tareas: date
    tareas_pendientes: list[TareaPendienteRelevo]


def autorizar_relevo(db: Db, actor: Usuario, estancia_id: int) -> None:
    if actor.rol == Rol.presidente:
        return

    autorizado = actor.rol == Rol.responsable or (
        actor.rol == Rol.asistente
        and tiene_permiso(db, actor, "reporte_relevo.ver")
    )
    if not autorizado:
        raise HTTPException(403, "Sin permiso para consultar el reporte de relevo")
    if actor.estancia_id != estancia_id:
        raise HTTPException(404, "Estancia no encontrada")


@router.get("/{estancia_id}/reporte-relevo")
def obtener_reporte_relevo(
    estancia_id: EstanciaId,
    asistencia_id: AsistenciaId,
    usuario: UsuarioActual,
    db: Db,
    asistencia_origen_id: Annotated[int | None, Query(gt=0)] = None,
) -> ReporteRelevo:
    autorizar_relevo(db, usuario, estancia_id)

    if db.get(Estancia, estancia_id) is None:
        raise HTTPException(404, "Estancia no encontrada")

    actual = db.scalar(
        select(Asistencia).where(
            Asistencia.id == asistencia_id,
            Asistencia.estancia_id == estancia_id,
        )
    )
    if actual is None:
        raise HTTPException(404, "Asistencia actual no encontrada")

    consulta_origen = (
        select(Asistencia, Bitacora)
        .join(Bitacora, Bitacora.asistencia_id == Asistencia.id)
        .where(
            Asistencia.estancia_id == estancia_id,
            Bitacora.estancia_id == estancia_id,
            Bitacora.creado_por_id == Asistencia.usuario_id,
            Asistencia.fin_programado <= actual.inicio_programado,
        )
    )
    if asistencia_origen_id is not None:
        consulta_origen = consulta_origen.where(Asistencia.id == asistencia_origen_id)

    fila = db.execute(
        consulta_origen.order_by(
            Asistencia.fin_programado.desc(),
            Asistencia.id.desc(),
        ).limit(1)
    ).one_or_none()

    if fila is None and asistencia_origen_id is not None:
        raise HTTPException(404, "Asistencia de origen no disponible para el relevo")

    turno_origen = None
    bitacora = None
    incidentes = []

    if fila is not None:
        origen, registro = fila
        turno_origen = TurnoRelevo.model_validate(origen)
        bitacora = BitacoraLectura.model_validate(registro)

        incidentes = [
            IncidenteRelevo.model_validate(incidente)
            for incidente in db.scalars(
                select(Incidente)
                .where(
                    Incidente.estancia_id == estancia_id,
                    Incidente.creado_en >= origen.inicio_programado,
                    Incidente.creado_en < origen.fin_programado,
                )
                .order_by(Incidente.creado_en, Incidente.id)
            )
        ]

    fecha_tareas = con_utc(actual.inicio_programado).astimezone(ZONA).date()
    tareas = db.scalars(
        select(Task)
        .join(DailyTaskSet, DailyTaskSet.id == Task.daily_task_set_id)
        .where(
            DailyTaskSet.estancia_id == estancia_id,
            DailyTaskSet.fecha == fecha_tareas,
            Task.completado.is_(False),
        )
        .order_by(Task.orden, Task.id)
    )

    return ReporteRelevo(
        estancia_id=estancia_id,
        actual=TurnoRelevo.model_validate(actual),
        origen=turno_origen,
        bitacora=bitacora,
        incidentes=incidentes,
        fecha_tareas=fecha_tareas,
        tareas_pendientes=[
            TareaPendienteRelevo.model_validate(tarea) for tarea in tareas
        ],
    )