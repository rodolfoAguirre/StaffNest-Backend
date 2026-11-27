from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import distinct, func, or_, select

from app.api.routes.asistencias.asistencias import ZONA
from app.dependencias import Db, PresidenteActual
from app.models.asistencia import Asistencia
from app.models.ausencia import Ausencia
from app.models.estancia import Estancia
from app.models.incidente import EstatusIncidente, Incidente
from app.models.sala import Sala
from app.models.solicitud import EstatusSolicitud, Solicitud
from app.models.usuario import EstatusUsuario, Rol, Usuario

router = APIRouter(prefix="/api/v1/presidencia", tags=["Presidencia"])

IdFiltro = Annotated[int | None, Query(ge=1, le=2_147_483_647)]


class PersonalEnTurno(BaseModel):
    programados: int
    presentes: int


class TotalesCobertura(PersonalEnTurno):
    requerido: int
    faltantes: int
    faltantes_programados: int
    porcentaje_cobertura: float | None


class CoberturaSala(TotalesCobertura):
    sala_id: int
    estancia_id: int
    nombre: str


class CoberturaLectura(BaseModel):
    corte: datetime
    estancia_id: int | None
    sala_id: int | None
    totales: TotalesCobertura
    salas: list[CoberturaSala]
    sin_sala: PersonalEnTurno | None


class GrupoPersonal(BaseModel):
    estancia_id: int | None
    rol: Rol
    estatus: EstatusUsuario
    total: int


class ResumenPresidencia(BaseModel):
    corte: datetime
    cobertura: CoberturaLectura
    salas_con_deficit: int
    personal: list[GrupoPersonal]
    solicitudes_pendientes: int
    incidentes_abiertos: int
    incidentes_en_revision: int


def porcentaje(presentes: int, requerido: int) -> float | None:
    return 100 * presentes / requerido if requerido else None


def calcular_cobertura(
    db: Db,
    corte: datetime,
    estancia_id: int | None = None,
    sala_id: int | None = None,
) -> CoberturaLectura:
    if estancia_id is not None and db.get(Estancia, estancia_id) is None:
        raise HTTPException(404, "Estancia no encontrada")

    consulta_salas = select(Sala.id, Sala.estancia_id, Sala.nombre, Sala.min_personal_requerido)
    if estancia_id is not None:
        consulta_salas = consulta_salas.where(Sala.estancia_id == estancia_id)
    if sala_id is not None:
        consulta_salas = consulta_salas.where(Sala.id == sala_id)

    # Las marcas y horarios se guardan en UTC sin zona.
    corte_db = corte.replace(tzinfo=None)
    fecha_local = corte.astimezone(ZONA).date()

    tiene_ausencia = (
        select(Ausencia.id)
        .where(
            Ausencia.usuario_id == Usuario.id,
            Ausencia.fecha_inicio <= fecha_local,
            Ausencia.fecha_fin >= fecha_local,
        )
        .exists()
    )
    presente = func.count(distinct(Usuario.id)).filter(
        Asistencia.entrada <= corte_db,
        or_(Asistencia.salida.is_(None), Asistencia.salida > corte_db),
    )
    conteos = (
        select(
            Usuario.estancia_id,
            Usuario.sala_id,
            func.count(distinct(Usuario.id)).label("programados"),
            presente.label("presentes"),
        )
        .join(Asistencia, Asistencia.usuario_id == Usuario.id)
        .where(
            Usuario.rol == Rol.empleado,
            Usuario.estatus.not_in((EstatusUsuario.baja, EstatusUsuario.transferido)),
            Asistencia.estancia_id == Usuario.estancia_id,
            Asistencia.inicio_programado <= corte_db,
            Asistencia.fin_programado > corte_db,
            ~tiene_ausencia,
        )
        .group_by(Usuario.estancia_id, Usuario.sala_id)
    )
    if estancia_id is not None:
        conteos = conteos.where(Usuario.estancia_id == estancia_id)
    if sala_id is not None:
        conteos = conteos.where(Usuario.sala_id == sala_id)

    conteo_por_sala = {
        (fila.estancia_id, fila.sala_id): PersonalEnTurno(
            programados=fila.programados,
            presentes=fila.presentes,
        )
        for fila in db.execute(conteos)
    }

    salas = []
    for fila in db.execute(consulta_salas.order_by(Sala.estancia_id, Sala.id)):
        conteo = conteo_por_sala.get((fila.estancia_id, fila.id))
        programados = conteo.programados if conteo else 0
        presentes = conteo.presentes if conteo else 0
        requerido = fila.min_personal_requerido
        salas.append(CoberturaSala(
            sala_id=fila.id,
            estancia_id=fila.estancia_id,
            nombre=fila.nombre,
            requerido=requerido,
            programados=programados,
            presentes=presentes,
            faltantes=max(0, requerido - presentes),
            faltantes_programados=max(0, requerido - programados),
            porcentaje_cobertura=porcentaje(presentes, requerido),
        ))

    if sala_id is not None and not salas:
        raise HTTPException(404, "Sala no encontrada")

    sin_sala = None
    if sala_id is None:
        sin_asignar = [
            conteo for (_, sala), conteo in conteo_por_sala.items() if sala is None
        ]
        sin_sala = PersonalEnTurno(
            programados=sum(fila.programados for fila in sin_asignar),
            presentes=sum(fila.presentes for fila in sin_asignar),
        )

    requerido = sum(sala.requerido for sala in salas)
    presentes = sum(sala.presentes for sala in salas)
    return CoberturaLectura(
        corte=corte,
        estancia_id=estancia_id,
        sala_id=sala_id,
        totales=TotalesCobertura(
            requerido=requerido,
            programados=sum(sala.programados for sala in salas),
            presentes=presentes,
            faltantes=sum(sala.faltantes for sala in salas),
            faltantes_programados=sum(sala.faltantes_programados for sala in salas),
            porcentaje_cobertura=porcentaje(presentes, requerido),
        ),
        salas=salas,
        sin_sala=sin_sala,
    )


@router.get("/cobertura")
def obtener_cobertura(
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    estancia_id: IdFiltro = None,
    sala_id: IdFiltro = None,
) -> CoberturaLectura:
    cobertura = calcular_cobertura(db, datetime.now(UTC), estancia_id, sala_id)
    response.headers["Cache-Control"] = "no-store"
    return cobertura


@router.get("/resumen")
def obtener_resumen(
    db: Db, presidente: PresidenteActual, response: Response
) -> ResumenPresidencia:
    corte = datetime.now(UTC)
    cobertura = calcular_cobertura(db, corte)

    consulta_personal = (
        select(Usuario.estancia_id, Usuario.rol, Usuario.estatus, func.count(Usuario.id))
        .group_by(Usuario.estancia_id, Usuario.rol, Usuario.estatus)
        .order_by(Usuario.estancia_id, Usuario.rol, Usuario.estatus)
    )
    personal = [
        GrupoPersonal(estancia_id=estancia_id, rol=rol, estatus=estatus, total=total)
        for estancia_id, rol, estatus, total in db.execute(consulta_personal)
    ]
    pendientes = db.scalar(
        select(func.count(Solicitud.id)).where(
            Solicitud.estatus == EstatusSolicitud.pendiente,
        )
    )
    incidentes = dict(db.execute(
        select(Incidente.estatus, func.count(Incidente.id))
        .where(Incidente.estatus.in_(
            (EstatusIncidente.abierto, EstatusIncidente.en_revision),
        ))
        .group_by(Incidente.estatus)
    ).all())

    response.headers["Cache-Control"] = "no-store"
    return ResumenPresidencia(
        corte=corte,
        cobertura=cobertura,
        salas_con_deficit=sum(sala.faltantes > 0 for sala in cobertura.salas),
        personal=personal,
        solicitudes_pendientes=pendientes,
        incidentes_abiertos=incidentes.get(EstatusIncidente.abierto, 0),
        incidentes_en_revision=incidentes.get(EstatusIncidente.en_revision, 0),
    )