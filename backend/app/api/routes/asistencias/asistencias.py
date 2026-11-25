from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia, EstatusEntrada
from app.models.auditoria import OperacionAuditoria
from app.models.ausencia import Ausencia
from app.models.permiso import Permiso
from app.models.tareas import (
    Task,
    TaskSetTemplate,
    TaskSetTemplateTaskTemplate,
    TaskTemplate,
    TipoTaskSetTemplate,
)
from app.models.turno_template import TurnoTemplate
from app.models.usuario import EstatusUsuario, Rol, Usuario
from app.models.usuario_permiso import UsuarioPermiso

from .turno_template import TurnoAlta, auditar


router = APIRouter(prefix="/api/v1/asistencias", tags=["Asistencias"])
ZONA = ZoneInfo("America/Monterrey")
IdPositivo = Annotated[int, Field(gt=0)]


class AsistenciaRapida(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usuario_id: IdPositivo


class AsistenciaAlta(AsistenciaRapida):
    fecha: date
    turno_template_id: IdPositivo | None = None
    turno_manual: TurnoAlta | None = None
    task_set_template_id: IdPositivo | None = None

    @model_validator(mode="after")
    def validar_origen(self):
        if self.turno_template_id is not None and self.turno_manual is not None:
            raise ValueError("Elige una plantilla o un turno manual")
        return self


class AsistenciaLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    estancia_id: int
    turno_template_id: int | None
    task_set_template_id: int | None
    nombre_turno: str
    inicio_programado: datetime
    fin_programado: datetime
    tolerancia_inicio: int
    tolerancia_fin: int
    entrada: datetime | None
    salida: datetime | None
    estatus_entrada: EstatusEntrada | None

    @field_validator("inicio_programado", "fin_programado", "entrada", "salida")
    @classmethod
    def devolver_utc(cls, valor):
        if valor is None:
            return None
        return valor.replace(tzinfo=UTC) if valor.tzinfo is None else valor.astimezone(UTC)


def consulta_visible(actor: Usuario):
    consulta = select(Asistencia)
    if actor.rol == Rol.presidente:
        return consulta
    if actor.rol == Rol.empleado:
        return consulta.where(Asistencia.usuario_id == actor.id)
    if actor.rol == Rol.responsable and actor.estancia_id is not None:
        return consulta.where(Asistencia.estancia_id == actor.estancia_id)
    raise HTTPException(403, "Sin permiso para consultar asistencias")


def autorizar_programacion(db: Db, actor: Usuario) -> None:
    if actor.rol == Rol.responsable:
        return
    if actor.rol == Rol.asistente:
        permiso = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == actor.id,
                Permiso.clave == "asistencia.crear",
            )
        )
        if permiso is not None:
            return
    raise HTTPException(403, "Sin permiso para programar asistencias")


def resolver_turno(db: Db, empleado: Usuario, datos: AsistenciaAlta):
    if datos.turno_manual is not None:
        return None, datos.turno_manual

    plantilla_id = datos.turno_template_id or empleado.turno_template_id
    if plantilla_id is None:
        raise HTTPException(409, "El empleado no tiene turno por defecto")

    plantilla = db.scalar(
        select(TurnoTemplate)
        .where(
            TurnoTemplate.id == plantilla_id,
            TurnoTemplate.estancia_id == empleado.estancia_id,
        )
        .with_for_update(read=True)
    )
    if plantilla is None:
        raise HTTPException(404, "Plantilla de turno no encontrada")
    return plantilla.id, plantilla


def copiar_tareas(
    db: Db, actor: Usuario, asistencia: Asistencia, conjunto_id: int, request_id: str
) -> None:
    membresia = TaskSetTemplateTaskTemplate
    filas = db.execute(
        select(TaskTemplate, membresia.orden)
        .join(membresia, membresia.task_template_id == TaskTemplate.id)
        .where(membresia.task_set_template_id == conjunto_id)
        .order_by(membresia.orden, TaskTemplate.id)
    )
    for origen, orden in filas:
        if origen.estancia_id != asistencia.estancia_id:
            raise HTTPException(409, "El conjunto contiene una tarea de otra estancia")
        tarea = Task(
            asistencia_id=asistencia.id,
            task_template_id=origen.id,
            nombre=origen.nombre,
            descripcion=origen.descripcion,
            orden=orden,
            completado=False,
        )
        db.add(tarea)
        db.flush()
        auditar(
            db, actor, request_id, OperacionAuditoria.insert,
            Task.__tablename__, tarea.id, None,
            {
                "asistencia_id": asistencia.id,
                "task_template_id": origen.id,
                "nombre": tarea.nombre,
                "descripcion": tarea.descripcion,
                "orden": orden,
                "completado": False,
            },
        )


def programar(db: Db, usuario: Usuario, datos: AsistenciaAlta) -> AsistenciaLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_programacion(db, actor)

    # Serializa la programación por empleado. Los futuros endpoints de
    # reprogramación y ausencias deben tomar este mismo bloqueo.
    empleado = db.scalar(
        select(Usuario)
        .where(
            Usuario.id == datos.usuario_id,
            Usuario.estancia_id == actor.estancia_id,
            Usuario.rol == Rol.empleado,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if empleado is None:
        raise HTTPException(404, "Empleado no encontrado")
    if empleado.estatus in (EstatusUsuario.baja, EstatusUsuario.transferido):
        raise HTTPException(409, "El estatus del empleado impide programarlo")
    if datos.fecha < datetime.now(ZONA).date():
        raise HTTPException(422, "La fecha local debe ser hoy o posterior")

    plantilla_id, turno = resolver_turno(db, empleado, datos)
    if turno.hora_fin == turno.hora_inicio:
        raise HTTPException(422, "El turno debe tener dos horas distintas")
    nocturno = turno.hora_fin < turno.hora_inicio
    if nocturno and datos.fecha == date.max:
        raise HTTPException(422, "La fecha de fin excede el intervalo permitido")
    fecha_fin = datos.fecha + timedelta(days=int(nocturno))

    inicio_local = datetime.combine(datos.fecha, turno.hora_inicio, tzinfo=ZONA)
    fin_local = datetime.combine(fecha_fin, turno.hora_fin, tzinfo=ZONA)
    try:
        inicio = inicio_local.astimezone(UTC).replace(tzinfo=None)
        fin = fin_local.astimezone(UTC).replace(tzinfo=None)
    except OverflowError:
        raise HTTPException(422, "Horario fuera del intervalo permitido") from None

    # El fin del turno es exclusivo. Un turno que termina a medianoche
    # no ocupa el día que acaba de empezar.
    ultimo_dia = (fin_local - timedelta(microseconds=1)).date()
    ausencia = db.scalar(
        select(Ausencia.id)
        .where(
            Ausencia.usuario_id == empleado.id,
            Ausencia.fecha_inicio <= ultimo_dia,
            Ausencia.fecha_fin >= datos.fecha,
        )
        .limit(1)
    )
    if ausencia is not None:
        raise HTTPException(409, "El turno coincide con una ausencia autorizada")

    solapada = db.scalar(
        select(Asistencia.id)
        .where(
            Asistencia.usuario_id == empleado.id,
            Asistencia.inicio_programado < fin,
            Asistencia.fin_programado > inicio,
        )
        .limit(1)
    )
    if solapada is not None:
        raise HTTPException(409, "El empleado ya tiene una asistencia en ese intervalo")

    conjunto_id = datos.task_set_template_id
    if conjunto_id is not None:
        conjunto = db.scalar(
            select(TaskSetTemplate)
            .where(
                TaskSetTemplate.id == conjunto_id,
                TaskSetTemplate.estancia_id == empleado.estancia_id,
            )
            .with_for_update(read=True)
        )
        if conjunto is None:
            raise HTTPException(404, "Conjunto de tareas no encontrado")
        if conjunto.tipo != TipoTaskSetTemplate.especifico:
            raise HTTPException(422, "La asistencia requiere un conjunto específico")

    asistencia = Asistencia(
        usuario_id=empleado.id,
        estancia_id=empleado.estancia_id,
        turno_template_id=plantilla_id,
        task_set_template_id=conjunto_id,
        nombre_turno=turno.nombre,
        inicio_programado=inicio,
        fin_programado=fin,
        tolerancia_inicio=turno.tolerancia_inicio,
        tolerancia_fin=turno.tolerancia_fin,
    )
    db.add(asistencia)
    db.flush()
    resultado = AsistenciaLectura.model_validate(asistencia)
    request_id = str(uuid4())
    auditar(
        db, actor, request_id, OperacionAuditoria.insert,
        Asistencia.__tablename__, asistencia.id, None, resultado.model_dump(mode="json"),
    )
    if conjunto_id is not None:
        copiar_tareas(db, actor, asistencia, conjunto_id, request_id)
    db.commit()
    return resultado


@router.get("", response_model=list[AsistenciaLectura])
def listar_asistencias(
    usuario: UsuarioActual,
    db: Db,
    usuario_id: IdPositivo | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = consulta_visible(usuario)
    if usuario_id is not None:
        consulta = consulta.where(Asistencia.usuario_id == usuario_id)
    return db.scalars(
        consulta.order_by(Asistencia.inicio_programado.desc(), Asistencia.id.desc())
        .offset(offset)
        .limit(limite)
    ).all()


@router.get("/{asistencia_id}", response_model=AsistenciaLectura)
def obtener_asistencia(asistencia_id: int, usuario: UsuarioActual, db: Db):
    asistencia = db.scalar(
        consulta_visible(usuario).where(Asistencia.id == asistencia_id)
    )
    if asistencia is None:
        raise HTTPException(404, "Asistencia no encontrada")
    return asistencia


@router.post("", status_code=201)
def crear_asistencia(
    datos: AsistenciaAlta, usuario: UsuarioActual, db: Db
) -> AsistenciaLectura:
    return programar(db, usuario, datos)


@router.post("/rapida", status_code=201)
def crear_asistencia_rapida(
    datos: AsistenciaRapida, usuario: UsuarioActual, db: Db
) -> AsistenciaLectura:
    alta = AsistenciaAlta(usuario_id=datos.usuario_id, fecha=datetime.now(ZONA).date())
    return programar(db, usuario, alta)