from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.api.routes.asistencias.asistencias import tiene_permiso
from app.dependencias import Db, UsuarioActual
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.incidente import EstatusIncidente, Incidente, TipoIncidente
from app.models.sala import Sala
from app.models.usuario import Rol, Usuario


router = APIRouter(prefix="/api/v1/incidentes", tags=["Incidentes"])

IdPositivo = Annotated[int, Field(strict=True, gt=0)]
CIERRES = {EstatusIncidente.resuelto, EstatusIncidente.descartado}


class IncidenteAlta(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = None
    tipo_incidente_id: IdPositivo
    titulo: str = Field(min_length=1, max_length=150)
    descripcion: str = Field(min_length=1, max_length=4000)
    sala_id: IdPositivo | None = None
    usuario_reportado_id: IdPositivo | None = None


class CambioEstadoIncidente(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    estatus: EstatusIncidente
    resolucion: str | None = Field(default=None, min_length=1, max_length=4000)
    resuelto_por_id: IdPositivo | None = None

    @model_validator(mode="after")
    def validar_cambio(self):
        if self.estatus == EstatusIncidente.abierto:
            raise ValueError("No se puede volver a abrir un incidente")
        if self.estatus in CIERRES:
            if self.resolucion is None:
                raise ValueError("La resolución es obligatoria para cerrar")
        elif self.resolucion is not None or self.resuelto_por_id is not None:
            raise ValueError("La resolución y el resolutor se usan al cerrar")
        return self


class IncidenteLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    estancia_id: int
    reportado_por_id: int
    usuario_reportado_id: int | None
    tipo_incidente_id: int
    estatus: EstatusIncidente | None
    titulo: str
    descripcion: str
    creado_en: datetime
    sala_id: int | None
    resuelto_por_id: int | None
    resuelto_en: datetime | None
    resolucion: str | None

    @field_validator("creado_en", "resuelto_en")
    @classmethod
    def normalizar_utc(cls, valor: datetime | None) -> datetime | None:
        if valor is None:
            return None
        if valor.tzinfo is None:
            return valor.replace(tzinfo=UTC)
        return valor.astimezone(UTC)


def autorizar_incidentes(db: Db, actor: Usuario, permiso: str) -> None:
    if actor.estancia_id is not None and (
        actor.rol == Rol.responsable
        or (actor.rol == Rol.asistente and tiene_permiso(db, actor, permiso))
    ):
        return
    raise HTTPException(403, "Sin permiso para esta operación sobre incidentes")


def consulta_incidentes(db: Db, actor: Usuario):
    consulta = select(Incidente)
    if actor.rol == Rol.presidente:
        return consulta
    autorizar_incidentes(db, actor, "incidente.ver")
    return consulta.where(Incidente.estancia_id == actor.estancia_id)


def validar_referencia_local(
    db: Db, modelo: type[Usuario] | type[Sala], id_registro: int, estancia_id: int
) -> None:
    consulta = (
        select(modelo.id)
        .where(modelo.id == id_registro, modelo.estancia_id == estancia_id)
        .with_for_update(read=True)
    )
    if db.scalar(consulta) is None:
        raise HTTPException(422, "Referencia inválida para la estancia")


def auditar_incidente(
    db: Db,
    actor: Usuario,
    operacion: OperacionAuditoria,
    resultado: IncidenteLectura,
    anteriores: dict | None = None,
) -> None:
    db.add(Auditoria(
        actor_usuario_id=actor.id,
        actor_identificador=actor.correo,
        operacion=operacion,
        tabla=Incidente.__tablename__,
        clave_registro={"id": str(resultado.id)},
        ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
        request_id=str(uuid4()),
        valores_anteriores=anteriores,
        valores_nuevos=resultado.model_dump(mode="json"),
    ))


def respuesta_alta_repetida(
    incidente: Incidente, actor: Usuario, campos: dict, response: Response
) -> IncidenteLectura:
    if (
        incidente.estancia_id != actor.estancia_id
        or incidente.reportado_por_id != actor.id
        or any(getattr(incidente, clave) != valor for clave, valor in campos.items())
    ):
        raise HTTPException(409, "El ID del incidente ya está en uso")
    response.status_code = 200
    return IncidenteLectura.model_validate(incidente)


@router.post("", status_code=201)
def crear_incidente(
    datos: IncidenteAlta, usuario: UsuarioActual, db: Db, response: Response
) -> IncidenteLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_incidentes(db, actor, "incidente.crear")
    incidente_id = datos.id if datos.id is not None else uuid4()
    campos = datos.model_dump(exclude={"id"})

    if datos.id is not None:
        existente = db.get(Incidente, incidente_id)
        if existente is not None:
            return respuesta_alta_repetida(existente, actor, campos, response)

    if db.get(TipoIncidente, datos.tipo_incidente_id) is None:
        raise HTTPException(422, "Tipo de incidente inválido")
    if datos.sala_id is not None:
        validar_referencia_local(db, Sala, datos.sala_id, actor.estancia_id)
    if datos.usuario_reportado_id is not None:
        validar_referencia_local(
            db, Usuario, datos.usuario_reportado_id, actor.estancia_id
        )

    incidente = db.scalar(
        insert(Incidente)
        .values(
            id=incidente_id,
            estancia_id=actor.estancia_id,
            reportado_por_id=actor.id,
            estatus=EstatusIncidente.abierto,
            creado_en=datetime.now(UTC).replace(tzinfo=None),
            **campos,
        )
        .on_conflict_do_nothing(index_elements=[Incidente.id])
        .returning(Incidente)
    )
    if incidente is None:
        existente = db.get(Incidente, incidente_id)
        if existente is None:
            raise HTTPException(409, "El ID del incidente ya está en uso")
        return respuesta_alta_repetida(existente, actor, campos, response)

    resultado = IncidenteLectura.model_validate(incidente)
    auditar_incidente(db, actor, OperacionAuditoria.insert, resultado)
    db.commit()
    return resultado


@router.get("", response_model=list[IncidenteLectura])
def listar_incidentes(
    usuario: UsuarioActual,
    db: Db,
    estatus: EstatusIncidente | None = None,
    tipo_incidente_id: Annotated[int | None, Query(gt=0)] = None,
    estancia_id: Annotated[int | None, Query(gt=0)] = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = consulta_incidentes(db, usuario)
    if estatus is not None:
        consulta = consulta.where(Incidente.estatus == estatus)
    if tipo_incidente_id is not None:
        consulta = consulta.where(Incidente.tipo_incidente_id == tipo_incidente_id)
    if estancia_id is not None:
        consulta = consulta.where(Incidente.estancia_id == estancia_id)

    return db.scalars(
        consulta.order_by(Incidente.creado_en.desc(), Incidente.id.desc())
        .offset(offset)
        .limit(limite)
    ).all()


@router.get("/{incidente_id}", response_model=IncidenteLectura)
def obtener_incidente(incidente_id: UUID, usuario: UsuarioActual, db: Db):
    incidente = db.scalar(
        consulta_incidentes(db, usuario).where(Incidente.id == incidente_id)
    )
    if incidente is None:
        raise HTTPException(404, "Incidente no encontrado")
    return incidente


@router.patch("/{incidente_id}/estado")
def cambiar_estado_incidente(
    incidente_id: UUID,
    datos: CambioEstadoIncidente,
    usuario: UsuarioActual,
    db: Db,
) -> IncidenteLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_incidentes(db, actor, "incidente.gestionar")
    incidente = db.scalar(
        select(Incidente)
        .where(
            Incidente.id == incidente_id,
            Incidente.estancia_id == actor.estancia_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if incidente is None:
        raise HTTPException(404, "Incidente no encontrado")

    if incidente.estatus == datos.estatus:
        if datos.estatus in CIERRES and (
            incidente.resolucion != datos.resolucion
            or incidente.resuelto_por_id != (datos.resuelto_por_id or actor.id)
        ):
            raise HTTPException(409, "El incidente ya tiene otra resolución")
        return IncidenteLectura.model_validate(incidente)

    if incidente.estatus in CIERRES:
        raise HTTPException(409, "El incidente ya está cerrado")

    anteriores = IncidenteLectura.model_validate(incidente).model_dump(mode="json")
    if datos.estatus in CIERRES:
        if datos.resuelto_por_id is not None and datos.resuelto_por_id != actor.id:
            validar_referencia_local(
                db, Usuario, datos.resuelto_por_id, actor.estancia_id
            )
        incidente.resuelto_por_id = datos.resuelto_por_id or actor.id
        incidente.resuelto_en = datetime.now(UTC).replace(tzinfo=None)
        incidente.resolucion = datos.resolucion

    incidente.estatus = datos.estatus
    resultado = IncidenteLectura.model_validate(incidente)
    auditar_incidente(db, actor, OperacionAuditoria.update, resultado, anteriores)
    db.commit()
    return resultado