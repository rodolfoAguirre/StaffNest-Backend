from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import select

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.api.routes.asistencias.asistencias import (
    ZONA,
    CorreccionMarcas,
    Reprogramacion,
    corregir_marcas,
    datos_auditoria_asistencia,
    reprogramar_asistencia,
    tiene_permiso,
)
from app.api.routes.asistencias.ausencias import (
    AusenciaLectura,
    aplicar_estatus_por_ausencia,
    retirar_turnos_del_periodo,
    validar_periodo,
)
from app.api.routes.asistencias.turno_template import auditar
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia, EstatusEntrada
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.solicitud import EstatusSolicitud, Solicitud, TipoSolicitud
from app.models.turno_template import TurnoTemplate

from app.models.usuario import Rol, Usuario
from app.models.ausencia import Ausencia, TipoAusencia
from app.models.usuario import EstatusUsuario, Rol, Usuario


router = APIRouter(prefix="/api/v1/solicitudes", tags=["Solicitudes"])

IdPositivo = Annotated[int, Field(strict=True, gt=0)]


class DetallesV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]


class Periodo(DetallesV1):
    fecha_inicio: date
    fecha_fin: date

    @model_validator(mode="after")
    def validar_fechas(self):
        if self.fecha_fin < self.fecha_inicio:
            raise ValueError("La fecha de fin debe ser igual o posterior al inicio")
        if self.fecha_fin == date.max:
            raise ValueError("Fecha de fin fuera del rango admitido")
        return self


class DetalleAsistencia(DetallesV1):
    asistencia_id: IdPositivo


class SalidaAnticipada(DetalleAsistencia):
    salida_solicitada: AwareDatetime


class AclaracionRetraso(DetalleAsistencia):
    modalidad: Literal["justificacion", "correccion"]
    entrada_correcta: AwareDatetime | None = None

    @model_validator(mode="after")
    def validar_modalidad(self):
        requiere_entrada = self.modalidad == "correccion"
        if requiere_entrada != (self.entrada_correcta is not None):
            raise ValueError("entrada_correcta es obligatoria solo para corrección")
        return self


class CambioTurno(DetalleAsistencia):
    nuevo_turno_template_id: IdPositivo


class ResolucionSolicitud(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    comentario: str = Field(min_length=1, max_length=2000)


ESQUEMAS_DETALLES = {
    "permiso": Periodo,
    "vacaciones": Periodo,
    "salida_anticipada": SalidaAnticipada,
    "aclaracion_retraso": AclaracionRetraso,
    "cambio_turno": CambioTurno,
}


TIPOS_DELEGABLES = {
    "salida_anticipada",
    "aclaracion_retraso",
    "cambio_turno",
}


class SolicitudAlta(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tipo_solicitud_id: IdPositivo
    motivo: str = Field(min_length=1, max_length=2000)
    detalles: dict[str, Any]


class SolicitudLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    usuario_id: int
    tipo_solicitud_id: int
    estatus: EstatusSolicitud
    motivo: str
    detalles: dict[str, Any]
    creada_en: datetime
    resuelta_por_id: int | None
    resuelta_en: datetime | None
    comentario_resolucion: str | None

    @field_validator("creada_en", "resuelta_en")
    @classmethod
    def agregar_zona_utc(cls, valor: datetime | None) -> datetime | None:
        if valor is None:
            return None
        if valor.tzinfo is None:
            return valor.replace(tzinfo=UTC)
        return valor.astimezone(UTC)


def utc_sin_zona(valor: datetime) -> datetime:
    try:
        return valor.astimezone(UTC).replace(tzinfo=None)
    except OverflowError:
        raise HTTPException(422, "Hora fuera del rango admitido") from None


def validar_detalles(
    db: Db, actor: Usuario, tipo: TipoSolicitud, datos: dict[str, Any]
) -> dict[str, Any]:
    esquema = ESQUEMAS_DETALLES.get(tipo.nombre)
    if esquema is None:
        raise HTTPException(422, "Tipo de solicitud no admitido")

    try:
        detalle = esquema.model_validate(datos)
    except ValidationError as exc:
        campos = [
            {"campo": ".".join(map(str, error["loc"])) or "detalles",
             "mensaje": error["msg"]}
            for error in exc.errors(include_input=False)
        ]
        raise HTTPException(422, detail=campos) from None

    resultado = detalle.model_dump(mode="json", exclude_none=True)
    ahora = datetime.now(UTC)
    marca_actual = ahora.replace(tzinfo=None)

    if isinstance(detalle, Periodo):
        if detalle.fecha_inicio < ahora.astimezone(ZONA).date():
            raise HTTPException(422, "La fecha de inicio debe ser hoy o posterior")
        return resultado

    asistencia = db.scalar(
        select(Asistencia).where(
            Asistencia.id == detalle.asistencia_id,
            Asistencia.usuario_id == actor.id,
            Asistencia.estancia_id == actor.estancia_id,
        )
    )
    if asistencia is None:
        raise HTTPException(404, "Asistencia no encontrada")

    if isinstance(detalle, SalidaAnticipada):
        salida = utc_sin_zona(detalle.salida_solicitada)
        if (
            asistencia.salida is not None
            or salida < marca_actual
            or not asistencia.inicio_programado < salida < asistencia.fin_programado
            or (asistencia.entrada is not None and salida < asistencia.entrada)
        ):
            raise HTTPException(409, "La salida solicitada ya no aplica al turno")

    elif isinstance(detalle, AclaracionRetraso):
        if (
            asistencia.entrada is None
            or asistencia.estatus_entrada != EstatusEntrada.entrada_tardia
        ):
            raise HTTPException(409, "La asistencia no tiene una entrada tardía")
        if detalle.entrada_correcta is not None:
            entrada = utc_sin_zona(detalle.entrada_correcta)
            if entrada > marca_actual or (
                asistencia.salida is not None and entrada > asistencia.salida
            ):
                raise HTTPException(422, "La entrada corregida tiene una hora inválida")

    elif isinstance(detalle, CambioTurno):
        if (
            asistencia.inicio_programado <= marca_actual
            or asistencia.entrada is not None
            or asistencia.salida is not None
        ):
            raise HTTPException(409, "La asistencia debe ser futura y estar sin marcas")

        plantilla = db.scalar(
            select(TurnoTemplate).where(
                TurnoTemplate.id == detalle.nuevo_turno_template_id,
                TurnoTemplate.estancia_id == actor.estancia_id,
            )
        )
        if plantilla is None:
            raise HTTPException(404, "Plantilla de turno no encontrada")

        resultado["turno_solicitado"] = {
            "nombre": plantilla.nombre,
            "hora_inicio": plantilla.hora_inicio.isoformat(),
            "hora_fin": plantilla.hora_fin.isoformat(),
            "tolerancia_inicio": plantilla.tolerancia_inicio,
            "tolerancia_fin": plantilla.tolerancia_fin,
        }

    return resultado


def consulta_solicitudes(db: Db, actor: Usuario):
    consulta = select(Solicitud)
    if actor.rol == Rol.presidente:
        return consulta
    if actor.rol == Rol.empleado:
        return consulta.where(Solicitud.usuario_id == actor.id)

    if actor.estancia_id is not None and (
        actor.rol == Rol.responsable
        or (actor.rol == Rol.asistente and tiene_permiso(db, actor, "solicitud.ver"))
    ):
        return consulta.join(Usuario, Usuario.id == Solicitud.usuario_id).where(
            Usuario.estancia_id == actor.estancia_id
        )

    raise HTTPException(403, "Sin permiso para consultar solicitudes")


def aplicar_ausencia_solicitada(
    db: Db,
    actor: Usuario,
    empleado: Usuario,
    solicitud: Solicitud,
    clave: str,
    detalles: dict[str, Any],
    instante: datetime,
    request_id: str,
) -> None:
    inicio = date.fromisoformat(detalles["fecha_inicio"])
    fin = date.fromisoformat(detalles["fecha_fin"])
    hoy = instante.astimezone(ZONA).date()
    ahora = instante.replace(tzinfo=None)

    desde, hasta = validar_periodo(db, empleado, inicio, fin, hoy)
    retirar_turnos_del_periodo(
        db, actor, empleado, desde, hasta, ahora, request_id
    )

    tipo = TipoAusencia(clave)
    ausencia = Ausencia(
        usuario_id=empleado.id,
        tipo=tipo,
        fecha_inicio=inicio,
        fecha_fin=fin,
        solicitud_id=solicitud.id,
    )
    db.add(ausencia)
    db.flush()
    auditar(
        db, actor, request_id, OperacionAuditoria.insert,
        Ausencia.__tablename__, ausencia.id, None,
        AusenciaLectura.model_validate(ausencia).model_dump(mode="json"),
    )

    if inicio == hoy:
        aplicar_estatus_por_ausencia(db, actor, empleado, tipo, request_id)


def aplicar_aprobacion(
    db: Db,
    actor: Usuario,
    empleado: Usuario,
    solicitud: Solicitud,
    tipo: TipoSolicitud,
    comentario: str,
    request_id: str,
) -> None:
    if empleado.rol != Rol.empleado or empleado.estatus in (
        EstatusUsuario.baja, EstatusUsuario.transferido
    ):
        raise HTTPException(409, "El estatus del solicitante impide aprobar")

    clave = tipo.nombre.strip().lower()
    detalles = dict(solicitud.detalles)
    turno_guardado = detalles.pop("turno_solicitado", None)

    asistencia = None
    if clave in TIPOS_DELEGABLES:
        asistencia = db.scalar(
            select(Asistencia)
            .where(
                Asistencia.id == detalles.get("asistencia_id"),
                Asistencia.usuario_id == empleado.id,
                Asistencia.estancia_id == actor.estancia_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if asistencia is None:
            raise HTTPException(409, "La asistencia solicitada ya no está disponible")

    instante = datetime.now(UTC)
    ahora = instante.replace(tzinfo=None)

    # Revalida el contrato y las condiciones del alta con los datos actuales.
    validados = validar_detalles(db, empleado, tipo, detalles)

    if asistencia is None:
        aplicar_ausencia_solicitada(
            db, actor, empleado, solicitud, clave, validados, instante, request_id
        )
        return

    anteriores = datos_auditoria_asistencia(asistencia)

    if clave == "salida_anticipada":
        asistencia.fin_programado = utc_sin_zona(
            datetime.fromisoformat(validados["salida_solicitada"])
        )

    elif clave == "aclaracion_retraso":
        if validados["modalidad"] == "correccion":
            corregir_marcas(
                asistencia,
                CorreccionMarcas(
                    operacion="corregir_marcas",
                    entrada=validados["entrada_correcta"],
                    motivo=comentario,
                ),
                ahora,
            )
            asistencia.observaciones = "\n".join(
                filter(None, [asistencia.observaciones, comentario])
            )

    elif clave == "cambio_turno":
        plantilla_id = validados["nuevo_turno_template_id"]
        plantilla = db.scalar(
            select(TurnoTemplate)
            .where(
                TurnoTemplate.id == plantilla_id,
                TurnoTemplate.estancia_id == actor.estancia_id,
            )
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
        if plantilla is None:
            raise HTTPException(409, "La plantilla solicitada ya no está disponible")

        turno_actual = {
            "nombre": plantilla.nombre,
            "hora_inicio": plantilla.hora_inicio.isoformat(),
            "hora_fin": plantilla.hora_fin.isoformat(),
            "tolerancia_inicio": plantilla.tolerancia_inicio,
            "tolerancia_fin": plantilla.tolerancia_fin,
        }
        if turno_guardado != turno_actual:
            raise HTTPException(409, "La plantilla cambió. Crea una solicitud nueva")

        fecha_local = (
            asistencia.inicio_programado.replace(tzinfo=UTC).astimezone(ZONA).date()
        )
        reprogramar_asistencia(
            db, actor, empleado, asistencia,
            Reprogramacion(
                operacion="reprogramar",
                fecha=fecha_local,
                turno_template_id=plantilla.id,
                motivo=comentario,
            ),
            ahora,
        )

    nuevos = datos_auditoria_asistencia(asistencia)
    if anteriores != nuevos:
        auditar(
            db, actor, request_id, OperacionAuditoria.update,
            Asistencia.__tablename__, asistencia.id, anteriores, nuevos,
        )


def resolver_solicitud(
    db: Db,
    usuario: Usuario,
    solicitud_id: UUID,
    datos: ResolucionSolicitud,
    destino: EstatusSolicitud,
) -> SolicitudLectura:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol != Rol.responsable and (
        actor.rol != Rol.asistente
        or not tiene_permiso(db, actor, "solicitud.resolver")
    ):
        raise HTTPException(403, "Sin permiso para resolver solicitudes")

    # El mismo bloqueo del usuario que usan traslados y programación.
    empleado = db.scalar(
        select(Usuario)
        .join(Solicitud, Solicitud.usuario_id == Usuario.id)
        .where(
            Solicitud.id == solicitud_id,
            Usuario.estancia_id == actor.estancia_id,
        )
        .with_for_update(of=Usuario)
        .execution_options(populate_existing=True)
    )
    if empleado is None:
        raise HTTPException(404, "Solicitud no encontrada")

    solicitud = db.scalar(
        select(Solicitud)
        .where(Solicitud.id == solicitud_id, Solicitud.usuario_id == empleado.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if solicitud is None:
        raise HTTPException(404, "Solicitud no encontrada")

    tipo = db.get(TipoSolicitud, solicitud.tipo_solicitud_id)
    if tipo is None:
        raise HTTPException(409, "El tipo de solicitud ya no está disponible")
    if (
        actor.rol == Rol.asistente
        and tipo.nombre.strip().lower() not in TIPOS_DELEGABLES
    ):
        raise HTTPException(403, "Este tipo de solicitud requiere un responsable")

    if solicitud.estatus == destino:
        return SolicitudLectura.model_validate(solicitud)
    if solicitud.estatus != EstatusSolicitud.pendiente:
        raise HTTPException(409, "La solicitud ya tiene otra resolución")

    anteriores = SolicitudLectura.model_validate(solicitud).model_dump(mode="json")
    request_id = str(uuid4())

    if destino == EstatusSolicitud.aprobada:
        aplicar_aprobacion(
            db, actor, empleado, solicitud, tipo, datos.comentario, request_id
        )

    solicitud.estatus = destino
    solicitud.resuelta_por_id = actor.id
    solicitud.resuelta_en = datetime.now(UTC).replace(tzinfo=None)
    solicitud.comentario_resolucion = datos.comentario

    respuesta = SolicitudLectura.model_validate(solicitud)
    db.add(Auditoria(
        actor_usuario_id=actor.id,
        actor_identificador=actor.correo,
        operacion=OperacionAuditoria.update,
        tabla=Solicitud.__tablename__,
        clave_registro={"id": str(solicitud.id)},
        ocurrido_en=solicitud.resuelta_en,
        valores_anteriores=anteriores,
        valores_nuevos=respuesta.model_dump(mode="json"),
        request_id=request_id,
    ))
    db.commit()
    return respuesta


@router.post("", status_code=201)
def crear_solicitud(
    datos: SolicitudAlta, usuario: UsuarioActual, db: Db
) -> SolicitudLectura:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol != Rol.empleado:
        raise HTTPException(403, "Solo un empleado puede crear solicitudes")

    tipo = db.get(TipoSolicitud, datos.tipo_solicitud_id)
    if tipo is None:
        raise HTTPException(422, "Tipo de solicitud inválido")

    solicitud = Solicitud(
        id=uuid4(),
        usuario_id=actor.id,
        tipo_solicitud_id=tipo.id,
        estatus=EstatusSolicitud.pendiente,
        motivo=datos.motivo,
        detalles=validar_detalles(db, actor, tipo, datos.detalles),
        creada_en=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(solicitud)
    db.flush()

    respuesta = SolicitudLectura.model_validate(solicitud)
    db.add(Auditoria(
        actor_usuario_id=actor.id,
        actor_identificador=actor.correo,
        operacion=OperacionAuditoria.insert,
        tabla=Solicitud.__tablename__,
        clave_registro={"id": str(solicitud.id)},
        ocurrido_en=solicitud.creada_en,
        valores_nuevos=respuesta.model_dump(mode="json"),
        request_id=str(uuid4()),
    ))
    db.commit()
    return respuesta


@router.get("", response_model=list[SolicitudLectura])
def listar_solicitudes(
    usuario: UsuarioActual,
    db: Db,
    estatus: EstatusSolicitud | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = consulta_solicitudes(db, usuario)
    if estatus is not None:
        consulta = consulta.where(Solicitud.estatus == estatus)

    return db.scalars(
        consulta.order_by(Solicitud.creada_en.desc(), Solicitud.id.desc())
        .offset(offset)
        .limit(limite)
    ).all()


@router.get("/{solicitud_id}", response_model=SolicitudLectura)
def obtener_solicitud(solicitud_id: UUID, usuario: UsuarioActual, db: Db):
    solicitud = db.scalar(
        consulta_solicitudes(db, usuario).where(Solicitud.id == solicitud_id)
    )
    if solicitud is None:
        raise HTTPException(404, "Solicitud no encontrada")
    return solicitud


@router.post("/{solicitud_id}/aprobar", response_model=SolicitudLectura)
def aprobar_solicitud(
    solicitud_id: UUID, datos: ResolucionSolicitud, usuario: UsuarioActual, db: Db
) -> SolicitudLectura:
    return resolver_solicitud(db, usuario, solicitud_id, datos, EstatusSolicitud.aprobada)


@router.post("/{solicitud_id}/rechazar", response_model=SolicitudLectura)
def rechazar_solicitud(
    solicitud_id: UUID, datos: ResolucionSolicitud, usuario: UsuarioActual, db: Db
) -> SolicitudLectura:
    return resolver_solicitud(db, usuario, solicitud_id, datos, EstatusSolicitud.rechazada)