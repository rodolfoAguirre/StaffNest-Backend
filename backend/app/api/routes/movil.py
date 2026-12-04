from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, PlainSerializer
from sqlalchemy import and_, or_, select

from app.api.routes.asistencias.asistencias import ZONA
from app.api.routes.estancias.estancias import EstanciaDetalle
from app.api.routes.estancias.salas import SalaAdministrativa
from app.dependencias import Db, IdentidadToken, usuario_actual
from app.models import (
    Asistencia, Bitacora, Estancia, Permiso, Sala, Sesion, TipoPersonal, Usuario,
    UsuarioPermiso,
)
from app.models.asistencia import EstatusEntrada
from app.models.usuario import EstatusUsuario, Rol

router = APIRouter(prefix="/api/v1/movil", tags=["Sincronización móvil"])


def fecha_sqlite(valor: datetime) -> str:
    utc = valor.replace(tzinfo=UTC) if valor.tzinfo is None else valor.astimezone(UTC)
    return utc.isoformat(timespec="milliseconds").replace("+00:00", "Z")


Fecha = Annotated[datetime, PlainSerializer(fecha_sqlite, return_type=str)]


class ContextoLocal(BaseModel):
    id: Literal[1] = 1
    usuario_id: int
    sesion_expira_en: Fecha
    ultima_actualizacion_en: Fecha


class EstanciaLocal(EstanciaDetalle):
    activo: bool
    latitud: float
    longitud: float


class SalaLocal(SalaAdministrativa):
    model_config = ConfigDict(from_attributes=True)

    estancia_id: int


class UsuarioLocal(BaseModel):
    id: int
    nombre: str
    apellido: str
    rol: Rol
    estatus: EstatusUsuario
    correo: str | None
    estancia_id: int | None
    sala_id: int | None
    tipo_personal_nombre: str | None


class AsistenciaLocal(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    estancia_id: int
    nombre_turno: str
    inicio_programado: Fecha
    fin_programado: Fecha
    entrada: Fecha | None
    salida: Fecha | None
    estatus_entrada: EstatusEntrada | None


class BitacoraLocal(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    asistencia_id: int
    creado_por_id: int
    titulo: str
    contenido: str
    creado_en: Fecha
    estado_sync: Literal["sincronizado"] = "sincronizado"
    motivo_rechazo: None = None


class PermisoLocal(BaseModel):
    clave: str


class Snapshot(BaseModel):
    contexto_local: ContextoLocal
    permiso_local: list[PermisoLocal]
    estancia: list[EstanciaLocal]
    sala: list[SalaLocal]
    usuario: list[UsuarioLocal]
    asistencia: list[AsistenciaLocal]
    bitacora: list[BitacoraLocal]


@router.get("/snapshot")
def descargar_snapshot(identidad: IdentidadToken, db: Db, response: Response) -> Snapshot:
    # Una misma vista de permisos, sesión y datos durante toda la descarga.
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    actor = usuario_actual(identidad, db)
    sesion = db.get(Sesion, identidad[0])
    ahora = datetime.now(UTC)
    response.headers["Cache-Control"] = "private, no-store"
    permisos = db.scalars(
        select(Permiso.clave).join(UsuarioPermiso)
        .where(UsuarioPermiso.usuario_id == actor.id).order_by(Permiso.clave)
    ).all() if actor.rol == Rol.asistente else []
    responsable = actor.rol == Rol.responsable
    plantilla = responsable or "personal.ver" in permisos
    ver_salas = responsable or "sala.ver" in permisos
    sede = actor.estancia_id if actor.rol != Rol.presidente else None
    estancias = db.scalars(select(Estancia).where(Estancia.id == sede)).all()
    salas = db.scalars(
        select(Sala).where(Sala.estancia_id == sede).order_by(Sala.id)
    ).all() if ver_salas else []
    ids_salas = {s.id for s in salas}

    hoy = ahora.astimezone(ZONA).date()
    desde = datetime.combine(hoy - timedelta(days=30), time.min, ZONA)
    hasta = datetime.combine(hoy + timedelta(days=8), time.min, ZONA)
    turnos = select(Asistencia).where(
        Asistencia.estancia_id == sede,
        or_(
            and_(
                Asistencia.fin_programado > desde.astimezone(UTC).replace(tzinfo=None),
                Asistencia.inicio_programado < hasta.astimezone(UTC).replace(tzinfo=None),
            ),
            and_(Asistencia.entrada <= ahora.replace(tzinfo=None), Asistencia.salida.is_(None)),
        ),
    )
    if not (responsable or "asistencia.ver" in permisos):
        turnos = turnos.where(Asistencia.usuario_id == actor.id)
    asistencias = db.scalars(turnos.order_by(Asistencia.id)).all()
    bitacoras = []
    if responsable or {"bitacora.crear", "bitacora.editar"}.intersection(permisos):
        consulta = select(Bitacora).where(
            Bitacora.estancia_id == sede,
            Bitacora.asistencia_id.in_(turnos.with_only_columns(Asistencia.id)),
        )
        if not responsable:
            consulta = consulta.where(Bitacora.creado_por_id == actor.id)
        bitacoras = db.scalars(consulta.order_by(Bitacora.id)).all()

    # Incluir los usuarios referenciados por turnos y bitácoras, incluso tras un traslado.
    referencias = {actor.id, *(a.usuario_id for a in asistencias), *(b.creado_por_id for b in bitacoras)}
    alcance = Usuario.id.in_(referencias)
    if plantilla and sede is not None:
        alcance = or_(alcance, Usuario.estancia_id == sede)
    personas = db.execute(
        select(Usuario, TipoPersonal.nombre).outerjoin(TipoPersonal)
        .where(alcance).order_by(Usuario.id)
    )
    usuarios = []
    for persona, tipo in personas:
        misma_estancia = sede is not None and persona.estancia_id == sede
        perfil_visible = persona.id == actor.id or (plantilla and misma_estancia)
        usuarios.append(UsuarioLocal(
            id=persona.id, nombre=persona.nombre, apellido=persona.apellido,
            rol=persona.rol, estatus=persona.estatus,
            correo=persona.correo if persona.id == actor.id else None,
            tipo_personal_nombre=tipo if perfil_visible else None,
            estancia_id=sede if misma_estancia else None,
            sala_id=persona.sala_id if perfil_visible and persona.sala_id in ids_salas else None,
        ))

    return Snapshot(
        contexto_local=ContextoLocal(usuario_id=actor.id, sesion_expira_en=sesion.expira_en,
                                     ultima_actualizacion_en=ahora),
        permiso_local=[PermisoLocal(clave=p) for p in permisos],
        estancia=estancias, sala=salas, usuario=usuarios,
        asistencia=asistencias, bitacora=bitacoras,
    )
