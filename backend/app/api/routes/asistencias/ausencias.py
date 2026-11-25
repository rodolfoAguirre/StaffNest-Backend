from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia
from app.models.auditoria import OperacionAuditoria
from app.models.ausencia import Ausencia, TipoAusencia
from app.models.bitacora import Bitacora
from app.models.tareas import Task
from app.models.usuario import EstatusUsuario, Rol, Usuario

from .asistencias import ZONA, datos_auditoria_asistencia
from .turno_template import auditar


router = APIRouter(prefix="/api/v1/ausencias", tags=["Ausencias"])


class AusenciaAlta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    usuario_id: int = Field(gt=0)
    tipo: TipoAusencia
    fecha_inicio: date
    fecha_fin: date


class AusenciaEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: TipoAusencia | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None

    @model_validator(mode="after")
    def validar_campos(self):
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo")
        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Los campos enviados deben tener valor")
        return self


class AusenciaLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    tipo: TipoAusencia
    fecha_inicio: date
    fecha_fin: date
    solicitud_id: UUID | None = None


def consulta_ausencias(actor: Usuario):
    consulta = select(Ausencia)

    if actor.rol == Rol.presidente:
        return consulta

    if actor.rol == Rol.empleado:
        return consulta.where(Ausencia.usuario_id == actor.id)

    if actor.rol == Rol.responsable and actor.estancia_id is not None:
        return (
            consulta.join(Usuario, Usuario.id == Ausencia.usuario_id)
            .where(Usuario.estancia_id == actor.estancia_id)
        )

    raise HTTPException(403, "Sin permiso para consultar ausencias")


def responsable_para_ausencias(db: Db, usuario: Usuario) -> Usuario:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol != Rol.responsable:
        raise HTTPException(403, "Se requiere el rol de responsable")
    return actor


def bloquear_empleado(db: Db, actor: Usuario, empleado_id: int) -> Usuario:
    empleado = db.scalar(
        select(Usuario)
        .where(
            Usuario.id == empleado_id,
            Usuario.estancia_id == actor.estancia_id,
            Usuario.rol == Rol.empleado,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if empleado is None:
        raise HTTPException(404, "Empleado no encontrado")
    return empleado


def ausencia_para_cambio(db: Db, actor: Usuario, ausencia_id: int):
    empleado_id = db.scalar(
        select(Ausencia.usuario_id)
        .join(Usuario, Usuario.id == Ausencia.usuario_id)
        .where(
            Ausencia.id == ausencia_id,
            Usuario.estancia_id == actor.estancia_id,
            Usuario.rol == Rol.empleado,
        )
    )
    if empleado_id is None:
        raise HTTPException(404, "Ausencia no encontrada")

    # Igual que en programación: primero se bloquea al empleado.
    empleado = bloquear_empleado(db, actor, empleado_id)
    ausencia = db.scalar(
        select(Ausencia)
        .where(Ausencia.id == ausencia_id, Ausencia.usuario_id == empleado.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if ausencia is None:
        raise HTTPException(404, "Ausencia no encontrada")
    if ausencia.fecha_inicio <= datetime.now(ZONA).date():
        raise HTTPException(409, "La ausencia ya inició y es de solo lectura")

    return empleado, ausencia


def validar_periodo(
    db: Db,
    empleado: Usuario,
    inicio: date,
    fin: date,
    hoy: date,
    excluir_id: int | None = None,
) -> tuple[datetime, datetime]:
    if empleado.estatus in (EstatusUsuario.baja, EstatusUsuario.transferido):
        raise HTTPException(409, "El estatus del empleado impide registrar una ausencia")
    if inicio < hoy:
        raise HTTPException(422, "La fecha de inicio debe ser hoy o posterior")
    if fin < inicio:
        raise HTTPException(422, "La fecha de fin debe ser igual o posterior al inicio")

    try:
        desde = datetime.combine(inicio, time.min, tzinfo=ZONA)
        hasta = datetime.combine(fin + timedelta(days=1), time.min, tzinfo=ZONA)
        desde_utc = desde.astimezone(UTC).replace(tzinfo=None)
        hasta_utc = hasta.astimezone(UTC).replace(tzinfo=None)
    except OverflowError:
        raise HTTPException(422, "El periodo excede las fechas admitidas") from None

    consulta = select(Ausencia.id).where(
        Ausencia.usuario_id == empleado.id,
        Ausencia.fecha_inicio <= fin,
        Ausencia.fecha_fin >= inicio,
    )
    if excluir_id is not None:
        consulta = consulta.where(Ausencia.id != excluir_id)
    if db.scalar(consulta.limit(1)) is not None:
        raise HTTPException(409, "El empleado ya tiene una ausencia en ese periodo")

    return desde_utc, hasta_utc


def retirar_turnos_del_periodo(
    db: Db,
    actor: Usuario,
    empleado: Usuario,
    desde: datetime,
    hasta: datetime,
    ahora: datetime,
    request_id: str,
) -> None:
    turnos = db.scalars(
        select(Asistencia)
        .where(
            Asistencia.usuario_id == empleado.id,
            Asistencia.inicio_programado < hasta,
            Asistencia.fin_programado > desde,
        )
        .order_by(Asistencia.id)
        .with_for_update()
    ).all()

    if not turnos:
        return

    for turno in turnos:
        if turno.estancia_id != actor.estancia_id:
            raise HTTPException(409, "Hay un turno de otra estancia en el periodo")
        if turno.entrada is not None or turno.salida is not None:
            raise HTTPException(409, "El periodo contiene una asistencia con marcas")
        if turno.inicio_programado <= ahora:
            raise HTTPException(409, "El periodo contiene un turno que ya comenzó")

    ids = [turno.id for turno in turnos]
    bitacora_id = db.scalar(
        select(Bitacora.id).where(Bitacora.asistencia_id.in_(ids)).limit(1)
    )
    if bitacora_id is not None:
        raise HTTPException(409, "Un turno del periodo ya tiene bitácora")

    tareas = db.scalars(
        select(Task)
        .where(Task.asistencia_id.in_(ids))
        .order_by(Task.id)
        .with_for_update()
    ).all()

    for tarea in tareas:
        anteriores = {
            columna.key: getattr(tarea, columna.key)
            for columna in Task.__table__.columns
        }
        auditar(
            db, actor, request_id, OperacionAuditoria.delete,
            Task.__tablename__, tarea.id, anteriores, None,
        )
        db.delete(tarea)

    db.flush()

    for turno in turnos:
        auditar(
            db, actor, request_id, OperacionAuditoria.delete,
            Asistencia.__tablename__, turno.id, datos_auditoria_asistencia(turno), None,
        )
        db.delete(turno)

    db.flush()


def aplicar_estatus_por_ausencia(
    db: Db,
    actor: Usuario,
    empleado: Usuario,
    tipo: TipoAusencia,
    request_id: str,
) -> None:
    nuevo = (
        EstatusUsuario.en_permiso
        if tipo == TipoAusencia.permiso
        else EstatusUsuario.en_vacaciones
    )
    if empleado.estatus == nuevo:
        return

    anterior = empleado.estatus
    empleado.estatus = nuevo
    auditar(
        db, actor, request_id, OperacionAuditoria.update,
        Usuario.__tablename__, empleado.id,
        {"estatus": anterior.value}, {"estatus": nuevo.value},
    )


@router.get("", response_model=list[AusenciaLectura])
def listar_ausencias(
    usuario: UsuarioActual,
    db: Db,
    usuario_id: Annotated[int | None, Query(gt=0)] = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = consulta_ausencias(usuario)
    if usuario_id is not None:
        consulta = consulta.where(Ausencia.usuario_id == usuario_id)

    return db.scalars(
        consulta.order_by(Ausencia.fecha_inicio.desc(), Ausencia.id.desc())
        .offset(offset)
        .limit(limite)
    ).all()


@router.get("/{ausencia_id}", response_model=AusenciaLectura)
def obtener_ausencia(ausencia_id: int, usuario: UsuarioActual, db: Db):
    ausencia = db.scalar(
        consulta_ausencias(usuario).where(Ausencia.id == ausencia_id)
    )
    if ausencia is None:
        raise HTTPException(404, "Ausencia no encontrada")
    return ausencia


@router.post("", status_code=201)
def crear_ausencia(
    datos: AusenciaAlta, usuario: UsuarioActual, db: Db
) -> AusenciaLectura:
    actor = responsable_para_ausencias(db, usuario)
    empleado = bloquear_empleado(db, actor, datos.usuario_id)

    instante = datetime.now(UTC)
    hoy = instante.astimezone(ZONA).date()
    desde, hasta = validar_periodo(
        db, empleado, datos.fecha_inicio, datos.fecha_fin, hoy
    )
    request_id = str(uuid4())
    retirar_turnos_del_periodo(
        db, actor, empleado, desde, hasta, instante.replace(tzinfo=None), request_id
    )

    ausencia = Ausencia(
        usuario_id=empleado.id,
        tipo=datos.tipo,
        fecha_inicio=datos.fecha_inicio,
        fecha_fin=datos.fecha_fin,
    )
    db.add(ausencia)
    db.flush()

    resultado = AusenciaLectura.model_validate(ausencia)
    auditar(
        db, actor, request_id, OperacionAuditoria.insert,
        Ausencia.__tablename__, ausencia.id, None, resultado.model_dump(mode="json"),
    )
    if datos.fecha_inicio == hoy:
        aplicar_estatus_por_ausencia(db, actor, empleado, datos.tipo, request_id)

    db.commit()
    return resultado


@router.patch("/{ausencia_id}")
def editar_ausencia(
    ausencia_id: int, datos: AusenciaEdicion, usuario: UsuarioActual, db: Db
) -> AusenciaLectura:
    actor = responsable_para_ausencias(db, usuario)
    empleado, ausencia = ausencia_para_cambio(db, actor, ausencia_id)

    cambios = datos.model_dump(exclude_unset=True)
    inicio = cambios.get("fecha_inicio", ausencia.fecha_inicio)
    fin = cambios.get("fecha_fin", ausencia.fecha_fin)
    instante = datetime.now(UTC)
    hoy = instante.astimezone(ZONA).date()
    desde, hasta = validar_periodo(db, empleado, inicio, fin, hoy, ausencia.id)

    anteriores = AusenciaLectura.model_validate(ausencia).model_dump(mode="json")
    request_id = str(uuid4())
    retirar_turnos_del_periodo(
        db, actor, empleado, desde, hasta, instante.replace(tzinfo=None), request_id
    )

    for campo, valor in cambios.items():
        setattr(ausencia, campo, valor)

    resultado = AusenciaLectura.model_validate(ausencia)
    nuevos = resultado.model_dump(mode="json")
    if nuevos != anteriores:
        auditar(
            db, actor, request_id, OperacionAuditoria.update,
            Ausencia.__tablename__, ausencia.id, anteriores, nuevos,
        )
    if inicio == hoy:
        aplicar_estatus_por_ausencia(db, actor, empleado, ausencia.tipo, request_id)

    db.commit()
    return resultado


@router.delete("/{ausencia_id}", status_code=204)
def revocar_ausencia(ausencia_id: int, usuario: UsuarioActual, db: Db) -> Response:
    actor = responsable_para_ausencias(db, usuario)
    _, ausencia = ausencia_para_cambio(db, actor, ausencia_id)

    anteriores = AusenciaLectura.model_validate(ausencia).model_dump(mode="json")
    auditar(
        db, actor, str(uuid4()), OperacionAuditoria.delete,
        Ausencia.__tablename__, ausencia.id, anteriores, None,
    )
    db.delete(ausencia)
    db.commit()
    return Response(status_code=204)