from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, AwareDatetime, StringConstraints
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
from app.models.bitacora import Bitacora

from .turno_template import TurnoAlta, auditar


router = APIRouter(prefix="/api/v1/asistencias", tags=["Asistencias"])
ZONA = ZoneInfo("America/Monterrey")
IdPositivo = Annotated[int, Field(gt=0)]

Motivo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]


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


class MotivoCambio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: Motivo


class Reprogramacion(MotivoCambio):
    operacion: Literal["reprogramar"]
    fecha: date
    turno_template_id: IdPositivo | None = None
    turno_manual: TurnoAlta | None = None

    @model_validator(mode="after")
    def validar_origen(self):
        if self.turno_template_id is not None and self.turno_manual is not None:
            raise ValueError("Elige una plantilla o un turno manual")
        return self


class CorreccionMarcas(MotivoCambio):
    operacion: Literal["corregir_marcas"]
    entrada: AwareDatetime | None = None
    salida: AwareDatetime | None = None

    @model_validator(mode="after")
    def validar_campos(self):
        if not self.model_fields_set.intersection({"entrada", "salida"}):
            raise ValueError("Indica la marca que quieres corregir")
        return self


class RegistroMarcas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operacion: Literal["registrar_marcas"]
    entrada: AwareDatetime | None = None
    salida: AwareDatetime | None = None

    @model_validator(mode="after")
    def validar_campos(self):
        campos = self.model_fields_set.intersection({"entrada", "salida"})
        if not campos:
            raise ValueError("Indica al menos una marca")
        if any(getattr(self, campo) is None for campo in campos):
            raise ValueError("Las marcas enviadas no admiten null")
        return self


def tiene_permiso(db: Db, actor: Usuario, clave: str) -> bool:
    return db.scalar(
        select(UsuarioPermiso.permiso_id)
        .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
        .where(UsuarioPermiso.usuario_id == actor.id, Permiso.clave == clave)
    ) is not None


def consulta_visible(db: Db, actor: Usuario):
    consulta = select(Asistencia)
    if actor.rol == Rol.presidente:
        return consulta
    if actor.rol == Rol.empleado:
        return consulta.where(Asistencia.usuario_id == actor.id)
    if actor.rol == Rol.responsable and actor.estancia_id is not None:
        return consulta.where(Asistencia.estancia_id == actor.estancia_id)
    if (
        actor.rol == Rol.asistente
        and actor.estancia_id is not None
        and tiene_permiso(db, actor, "asistencia.ver")
    ):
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


def horario_validado(
    db: Db,
    empleado: Usuario,
    datos: AsistenciaAlta,
    excluir_id: int | None = None,
):
    if datos.fecha < datetime.now(ZONA).date():
        raise HTTPException(422, "La fecha local debe ser hoy o posterior")

    plantilla_id, turno = resolver_turno(db, empleado, datos)
    if turno.hora_fin == turno.hora_inicio:
        raise HTTPException(422, "El turno debe tener dos horas distintas")

    nocturno = turno.hora_fin < turno.hora_inicio
    try:
        fecha_fin = datos.fecha + timedelta(days=int(nocturno))
        inicio_local = datetime.combine(datos.fecha, turno.hora_inicio, tzinfo=ZONA)
        fin_local = datetime.combine(fecha_fin, turno.hora_fin, tzinfo=ZONA)
        inicio = inicio_local.astimezone(UTC).replace(tzinfo=None)
        fin = fin_local.astimezone(UTC).replace(tzinfo=None)
    except OverflowError:
        raise HTTPException(422, "Horario fuera del intervalo permitido") from None

    # Si el turno termina a medianoche, el día siguiente queda libre.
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

    conflicto = select(Asistencia.id).where(
        Asistencia.usuario_id == empleado.id,
        Asistencia.inicio_programado < fin,
        Asistencia.fin_programado > inicio,
    )
    if excluir_id is not None:
        conflicto = conflicto.where(Asistencia.id != excluir_id)

    if db.scalar(conflicto.limit(1)) is not None:
        raise HTTPException(409, "El empleado ya tiene una asistencia en ese intervalo")

    return plantilla_id, turno, inicio, fin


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

    plantilla_id, turno, inicio, fin = horario_validado(db, empleado, datos)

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


def asistencia_para_cambio(
    db: Db, usuario: Usuario, asistencia_id: int, *, registro_manual: bool = False
) -> tuple[Usuario, Usuario, Asistencia]:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol != Rol.responsable:
        if not (
            registro_manual
            and actor.rol == Rol.asistente
            and tiene_permiso(db, actor, "asistencia.registrar")
        ):
            raise HTTPException(403, "Sin permiso para modificar esta asistencia")

    alcance = select(Asistencia).where(
        Asistencia.id == asistencia_id,
        Asistencia.estancia_id == actor.estancia_id,
    )
    empleado_id = db.scalar(alcance.with_only_columns(Asistencia.usuario_id))
    if empleado_id is None:
        raise HTTPException(404, "Asistencia no encontrada")

    # Mismo orden que en programación: primero el empleado, luego la asistencia.
    empleado = db.scalar(
        select(Usuario)
        .where(Usuario.id == empleado_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    asistencia = db.scalar(
        alcance.with_for_update().execution_options(populate_existing=True)
    )
    if empleado is None or asistencia is None:
        raise HTTPException(404, "Asistencia no encontrada")

    if registro_manual and (
        empleado.rol != Rol.empleado or empleado.estancia_id != actor.estancia_id
    ):
        raise HTTPException(404, "Empleado no encontrado en esta estancia")

    return actor, empleado, asistencia


def exigir_futura_sin_marcas(asistencia: Asistencia, ahora: datetime) -> None:
    if (
        asistencia.inicio_programado <= ahora
        or asistencia.entrada is not None
        or asistencia.salida is not None
    ):
        raise HTTPException(409, "Se requiere una asistencia futura sin marcas")


def hora_local_turno(valor_utc: datetime):
    return valor_utc.replace(tzinfo=UTC).astimezone(ZONA).time()


def reprogramar_asistencia(
    db: Db,
    empleado: Usuario,
    asistencia: Asistencia,
    datos: Reprogramacion,
    ahora: datetime,
) -> None:
    exigir_futura_sin_marcas(asistencia, ahora)

    if (
        empleado.estancia_id != asistencia.estancia_id
        or empleado.rol != Rol.empleado
        or empleado.estatus in (EstatusUsuario.baja, EstatusUsuario.transferido)
    ):
        raise HTTPException(409, "El empleado no se puede programar en esta estancia")

    conservar_turno = datos.turno_template_id is None and datos.turno_manual is None
    manual = datos.turno_manual
    if conservar_turno:
        # Si solo se cambia el día, usar el horario guardado en la asistencia.
        manual = TurnoAlta(
            nombre=asistencia.nombre_turno,
            hora_inicio=hora_local_turno(asistencia.inicio_programado),
            hora_fin=hora_local_turno(asistencia.fin_programado),
            tolerancia_inicio=asistencia.tolerancia_inicio,
            tolerancia_fin=asistencia.tolerancia_fin,
        )

    alta = AsistenciaAlta(
        usuario_id=empleado.id,
        fecha=datos.fecha,
        turno_manual=manual,
        turno_template_id=datos.turno_template_id,
    )
    plantilla_id, turno, inicio, fin = horario_validado(
        db, empleado, alta, excluir_id=asistencia.id
    )
    if inicio <= ahora:
        raise HTTPException(409, "El nuevo horario debe ser futuro")

    if not conservar_turno:
        asistencia.turno_template_id = plantilla_id
    asistencia.nombre_turno = turno.nombre
    asistencia.inicio_programado = inicio
    asistencia.fin_programado = fin
    asistencia.tolerancia_inicio = turno.tolerancia_inicio
    asistencia.tolerancia_fin = turno.tolerancia_fin


def corregir_marcas(
    asistencia: Asistencia, datos: CorreccionMarcas, ahora: datetime
) -> None:
    hoy = ahora.replace(tzinfo=UTC).astimezone(ZONA).date()
    fecha_turno = (
        asistencia.inicio_programado.replace(tzinfo=UTC).astimezone(ZONA).date()
    )
    if fecha_turno not in (hoy, hoy - timedelta(days=1)):
        raise HTTPException(409, "Solo se permiten correcciones de hoy o ayer")

    # Omitir una marca conserva su valor. Mandar null la borra.
    marcas = {"entrada": asistencia.entrada, "salida": asistencia.salida}
    for campo in datos.model_fields_set.intersection(marcas):
        valor = getattr(datos, campo)
        marcas[campo] = (
            valor.astimezone(UTC).replace(tzinfo=None) if valor is not None else None
        )

    entrada = marcas["entrada"]
    salida = marcas["salida"]
    if any(marca is not None and marca > ahora for marca in marcas.values()):
        raise HTTPException(422, "La marca no puede estar en el futuro")
    if salida is not None and (entrada is None or salida < entrada):
        raise HTTPException(422, "La salida requiere una entrada anterior o igual")

    asistencia.entrada = entrada
    asistencia.salida = salida

    if entrada is None:
        if asistencia.estatus_entrada != EstatusEntrada.ausente:
            asistencia.estatus_entrada = None
    elif entrada < asistencia.inicio_programado:
        asistencia.estatus_entrada = EstatusEntrada.entrada_temprana
    elif entrada - asistencia.inicio_programado <= timedelta(
        minutes=asistencia.tolerancia_inicio
    ):
        asistencia.estatus_entrada = EstatusEntrada.a_tiempo
    else:
        asistencia.estatus_entrada = EstatusEntrada.entrada_tardia


def registrar_marcas_manuales(
    asistencia: Asistencia, datos: RegistroMarcas, ahora: datetime
) -> None:
    marcas = {"entrada": asistencia.entrada, "salida": asistencia.salida}
    for campo in datos.model_fields_set.intersection(marcas):
        valor = getattr(datos, campo).astimezone(UTC).replace(tzinfo=None)
        existente = marcas[campo]
        if existente is not None and existente != valor:
            raise HTTPException(409, "La marca ya existe; requiere corrección del responsable")
        marcas[campo] = valor

    entrada, salida = marcas["entrada"], marcas["salida"]
    if any(marca is not None and marca > ahora for marca in marcas.values()):
        raise HTTPException(422, "La marca no puede estar en el futuro")
    if salida is not None and (entrada is None or salida < entrada):
        raise HTTPException(422, "La salida requiere una entrada anterior o igual")

    asistencia.entrada = entrada
    asistencia.salida = salida
    if entrada is not None:
        if entrada < asistencia.inicio_programado:
            asistencia.estatus_entrada = EstatusEntrada.entrada_temprana
        elif entrada - asistencia.inicio_programado <= timedelta(
            minutes=asistencia.tolerancia_inicio
        ):
            asistencia.estatus_entrada = EstatusEntrada.a_tiempo
        else:
            asistencia.estatus_entrada = EstatusEntrada.entrada_tardia


def datos_auditoria_asistencia(asistencia: Asistencia) -> dict:
    return {
        **AsistenciaLectura.model_validate(asistencia).model_dump(mode="json"),
        "observaciones": asistencia.observaciones,
    }


@router.get("", response_model=list[AsistenciaLectura])
def listar_asistencias(
    usuario: UsuarioActual,
    db: Db,
    usuario_id: IdPositivo | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = consulta_visible(db, usuario)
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
        consulta_visible(db, usuario).where(Asistencia.id == asistencia_id)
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


@router.patch("/{asistencia_id}", response_model=AsistenciaLectura)
def editar_asistencia(
    asistencia_id: int,
    datos: Annotated[
        Reprogramacion | CorreccionMarcas | RegistroMarcas,
        Field(discriminator="operacion"),
    ],
    usuario: UsuarioActual,
    db: Db,
) -> AsistenciaLectura:
    actor, empleado, asistencia = asistencia_para_cambio(
        db, usuario, asistencia_id, registro_manual=isinstance(datos, RegistroMarcas)
    )
    ahora = datetime.now(UTC).replace(tzinfo=None)
    anteriores = datos_auditoria_asistencia(asistencia)

    if isinstance(datos, RegistroMarcas):
        registrar_marcas_manuales(asistencia, datos, ahora)
    elif isinstance(datos, CorreccionMarcas):
        corregir_marcas(asistencia, datos, ahora)
    else:
        reprogramar_asistencia(db, empleado, asistencia, datos, ahora)

    if datos_auditoria_asistencia(asistencia) != anteriores:
        if not isinstance(datos, RegistroMarcas):
            asistencia.observaciones = "\n".join(
                filter(None, [asistencia.observaciones, datos.motivo])
            )
        auditar(
            db, actor, str(uuid4()), OperacionAuditoria.update,
            Asistencia.__tablename__, asistencia.id,
            anteriores, datos_auditoria_asistencia(asistencia),
        )

    respuesta = AsistenciaLectura.model_validate(asistencia)
    db.commit()
    return respuesta


@router.delete("/{asistencia_id}", status_code=204)
def eliminar_asistencia(
    asistencia_id: int, datos: MotivoCambio, usuario: UsuarioActual, db: Db
) -> Response:
    actor, _, asistencia = asistencia_para_cambio(db, usuario, asistencia_id)
    exigir_futura_sin_marcas(asistencia, datetime.now(UTC).replace(tzinfo=None))

    bitacora_id = db.scalar(
        select(Bitacora.id).where(Bitacora.asistencia_id == asistencia.id)
    )
    if bitacora_id is not None:
        raise HTTPException(409, "La asistencia tiene bitácora")

    request_id = str(uuid4())
    tareas = db.scalars(
        select(Task)
        .where(Task.asistencia_id == asistencia.id)
        .with_for_update()
    ).all()

    for tarea in tareas:
        anteriores = {
            columna.key: getattr(tarea, columna.key)
            for columna in Task.__table__.columns
        }
        auditar(
            db, actor, request_id, OperacionAuditoria.delete,
            Task.__tablename__, tarea.id, anteriores, {"motivo": datos.motivo},
        )
        db.delete(tarea)

    db.flush()
    auditar(
        db, actor, request_id, OperacionAuditoria.delete,
        Asistencia.__tablename__, asistencia.id,
        datos_auditoria_asistencia(asistencia), {"motivo": datos.motivo},
    )
    db.delete(asistencia)
    db.commit()
    return Response(status_code=204)