from typing import Annotated, Literal
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, AwareDatetime
from sqlalchemy import select

from app.dependencias import Db, UsuarioActual
from app.models.estancia import Estancia
from app.models.asistencia import Asistencia
from app.models.ausencia import Ausencia
from app.models.permiso import Permiso
from app.models.turno_template import TurnoTemplate
from app.models.usuario import EstatusUsuario, Rol, Usuario
from app.models.usuario_permiso import UsuarioPermiso


router = APIRouter(prefix="/api/v1/estancias", tags=["Estancias"])


ZONA_ESTANCIAS = ZoneInfo("America/Monterrey")


class EstanciaResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class EstanciaDetalle(EstanciaResumen):
    calle: str | None
    numero_exterior: str | None
    colonia: str | None
    codigo_postal: str | None
    ciudad: str | None
    municipio: str | None
    estado: str | None

class AutoridadLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    nombre: str
    apellido: str
    correo: str
    rol: Rol


class TurnoPersonal(BaseModel):
    id: int
    turno_template_id: int | None
    nombre_turno: str
    inicio_programado: AwareDatetime
    fin_programado: AwareDatetime


class PersonalEstancia(BaseModel):
    id: int
    nombre: str
    apellido: str
    rol: Rol
    estatus: EstatusUsuario
    estancia_id: int
    sala_id: int | None
    tipo_personal_id: int | None
    turno_default_id: int | None
    turno: TurnoPersonal | None
    turno_distinto_del_default: bool | None
    disponibilidad: Literal[
        "disponible", "en_turno", "en_ausencia", "sin_programacion", "no_disponible"
    ]
    motivo: str


def autorizar_lectura_personal(db: Db, actor: Usuario, estancia_id: int) -> None:
    if actor.rol == Rol.presidente:
        return

    autorizado = actor.rol == Rol.responsable
    if actor.rol == Rol.asistente:
        autorizado = bool(db.scalar(
            select(
                select(UsuarioPermiso.permiso_id)
                .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
                .where(
                    UsuarioPermiso.usuario_id == actor.id,
                    Permiso.clave == "personal.ver",
                )
                .exists()
            )
        ))

    if not autorizado:
        raise HTTPException(403, "Sin permiso para consultar personal")
    if actor.estancia_id != estancia_id:
        raise HTTPException(404, "Estancia no encontrada")


def utc_con_zona(valor: datetime) -> datetime:
    return valor.replace(tzinfo=UTC) if valor.tzinfo is None else valor.astimezone(UTC)


def turno_distinto(asistencia: Asistencia, default: TurnoTemplate | None) -> bool | None:
    if default is None or asistencia.turno_template_id is None:
        return None

    inicio_local = utc_con_zona(asistencia.inicio_programado).astimezone(ZONA_ESTANCIAS)
    fin_local = utc_con_zona(asistencia.fin_programado).astimezone(ZONA_ESTANCIAS)
    return (
        asistencia.turno_template_id != default.id
        or asistencia.nombre_turno != default.nombre
        or inicio_local.time() != default.hora_inicio
        or fin_local.time() != default.hora_fin
    )


def disponibilidad_personal(
    persona: Usuario,
    asistencia: Asistencia | None,
    en_ausencia: bool,
    instante: datetime,
) -> tuple[
    Literal["disponible", "en_turno", "en_ausencia", "sin_programacion", "no_disponible"],
    str,
]:
    if persona.estatus in (EstatusUsuario.baja, EstatusUsuario.transferido):
        return "no_disponible", "La cuenta está de baja o transferida"
    if en_ausencia:
        return "en_ausencia", "Tiene una ausencia autorizada en esa fecha"
    if asistencia is None:
        return "sin_programacion", "No tiene un turno programado a esa hora"
    if asistencia.salida is not None and utc_con_zona(asistencia.salida) <= instante:
        return "no_disponible", "Ya registró la salida del turno"
    if asistencia.entrada is not None and utc_con_zona(asistencia.entrada) <= instante:
        return "en_turno", "Registró entrada y aún no había registrado salida"
    return "disponible", "Tiene turno programado y aún no había registrado entrada"


@router.get("", response_model=list[EstanciaResumen])
def listar_estancias(
    usuario: UsuarioActual,
    db: Db,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    if usuario.rol != Rol.presidente:
        raise HTTPException(403, "Sin permiso para listar estancias")

    consulta = (
        select(Estancia)
        .order_by(Estancia.id)
        .offset(offset)
        .limit(limite)
    )
    return db.scalars(consulta).all()


@router.get("/{estancia_id}", response_model=EstanciaDetalle)
def obtener_estancia(estancia_id: int, usuario: UsuarioActual, db: Db):
    consulta = select(Estancia).where(Estancia.id == estancia_id)

    if usuario.rol in (Rol.empleado, Rol.responsable, Rol.asistente):
        consulta = consulta.where(Estancia.id == usuario.estancia_id)
    elif usuario.rol != Rol.presidente:
        raise HTTPException(403, "Sin permiso para consultar estancias")

    estancia = db.scalar(consulta)
    if estancia is None:
        raise HTTPException(404, "Estancia no encontrada")

    return estancia


@router.get("/{estancia_id}/autoridades", response_model=list[AutoridadLectura])
def listar_autoridades(estancia_id: int, usuario: UsuarioActual, db: Db):
    if usuario.rol != Rol.empleado:
        raise HTTPException(403, "Sin permiso para consultar autoridades")

    if usuario.estancia_id != estancia_id:
        raise HTTPException(404, "Estancia no encontrada")

    consulta = (
        select(Usuario)
        .where(
            Usuario.estancia_id == estancia_id,
            Usuario.rol.in_((Rol.responsable, Rol.asistente)),
            Usuario.estatus.not_in((EstatusUsuario.baja, EstatusUsuario.transferido)),
        )
        .order_by(Usuario.apellido, Usuario.nombre, Usuario.id)
    )
    return db.scalars(consulta).all()


@router.get(
    "/{estancia_id}/personal",
    response_model=list[PersonalEstancia],
)
def listar_personal_estancia(
    estancia_id: int,
    usuario: UsuarioActual,
    db: Db,
    referencia: AwareDatetime | None = None,
    sala_id: Annotated[int | None, Query(gt=0)] = None,
    tipo_personal_id: Annotated[int | None, Query(gt=0)] = None,
    estatus: EstatusUsuario | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PersonalEstancia]:
    autorizar_lectura_personal(db, usuario, estancia_id)
    if db.get(Estancia, estancia_id) is None:
        raise HTTPException(404, "Estancia no encontrada")

    instante = datetime.now(UTC) if referencia is None else referencia.astimezone(UTC)
    utc_sin_zona = instante.replace(tzinfo=None)
    fecha_local = instante.astimezone(ZONA_ESTANCIAS).date()

    consulta = select(Usuario).where(Usuario.estancia_id == estancia_id)
    if sala_id is not None:
        consulta = consulta.where(Usuario.sala_id == sala_id)
    if tipo_personal_id is not None:
        consulta = consulta.where(Usuario.tipo_personal_id == tipo_personal_id)
    if estatus is not None:
        consulta = consulta.where(Usuario.estatus == estatus)

    personal = db.scalars(
        consulta.order_by(Usuario.id).offset(offset).limit(limite)
    ).all()
    if not personal:
        return []

    ids = [persona.id for persona in personal]
    asistencias = db.scalars(
        select(Asistencia)
        .where(
            Asistencia.estancia_id == estancia_id,
            Asistencia.usuario_id.in_(ids),
            Asistencia.inicio_programado <= utc_sin_zona,
            Asistencia.fin_programado > utc_sin_zona,
        )
        .order_by(Asistencia.inicio_programado.desc(), Asistencia.id.desc())
    )
    turno_por_usuario: dict[int, Asistencia] = {}
    for asistencia in asistencias:
        turno_por_usuario.setdefault(asistencia.usuario_id, asistencia)

    ausentes = set(db.scalars(
        select(Ausencia.usuario_id).where(
            Ausencia.usuario_id.in_(ids),
            Ausencia.fecha_inicio <= fecha_local,
            Ausencia.fecha_fin >= fecha_local,
        )
    ))

    ids_default = {
        persona.turno_template_id
        for persona in personal
        if persona.turno_template_id is not None
    }
    defaults = {
        turno.id: turno
        for turno in db.scalars(
            select(TurnoTemplate).where(
                TurnoTemplate.estancia_id == estancia_id,
                TurnoTemplate.id.in_(ids_default),
            )
        )
    }

    resultado = []
    for persona in personal:
        asistencia = turno_por_usuario.get(persona.id)
        default = defaults.get(persona.turno_template_id)
        disponibilidad, motivo = disponibilidad_personal(
            persona, asistencia, persona.id in ausentes, instante
        )

        turno = None
        distinto = None
        if asistencia is not None:
            turno = TurnoPersonal(
                id=asistencia.id,
                turno_template_id=asistencia.turno_template_id,
                nombre_turno=asistencia.nombre_turno,
                inicio_programado=utc_con_zona(asistencia.inicio_programado),
                fin_programado=utc_con_zona(asistencia.fin_programado),
            )
            distinto = turno_distinto(asistencia, default)

        resultado.append(PersonalEstancia(
            id=persona.id,
            nombre=persona.nombre,
            apellido=persona.apellido,
            rol=persona.rol,
            estatus=persona.estatus,
            estancia_id=estancia_id,
            sala_id=persona.sala_id,
            tipo_personal_id=persona.tipo_personal_id,
            turno_default_id=default.id if default is not None else None,
            turno=turno,
            turno_distinto_del_default=distinto,
            disponibilidad=disponibilidad,
            motivo=motivo,
        ))

    return resultado