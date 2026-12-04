from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.api.routes.asistencias.asistencias import ZONA, tiene_permiso
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.bitacora import Bitacora
from app.models.usuario import Rol, Usuario

router = APIRouter(prefix="/api/v1/bitacoras", tags=["Bitácoras"])

VENTANA_BITACORA = timedelta(hours=1)
PERMISO_CREAR = "bitacora.crear"
PERMISO_EDITAR = "bitacora.editar"

Titulo = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
Contenido = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
]


class BitacoraAlta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID | None = None
    creado_en: AwareDatetime | None = None
    asistencia_id: Annotated[int, Field(gt=0)]
    titulo: Titulo | None = None
    contenido: Contenido


class BitacoraEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titulo: Titulo | None = None
    contenido: Contenido | None = None

    @model_validator(mode="after")
    def validar_cambios(self):
        cambios = self.model_dump(exclude_unset=True)
        if not cambios:
            raise ValueError("Envía el título o el contenido")
        if any(valor is None for valor in cambios.values()):
            raise ValueError("El título y el contenido deben contener texto")
        return self


class BitacoraLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    estancia_id: int
    creado_por_id: int
    asistencia_id: int
    titulo: str
    contenido: str
    creado_en: datetime

    @field_validator("creado_en")
    @classmethod
    def devolver_utc(cls, valor: datetime) -> datetime:
        if valor.tzinfo is None:
            return valor.replace(tzinfo=UTC)
        return valor.astimezone(UTC)


def consulta_visible(db: Db, actor: Usuario):
    consulta = select(Bitacora)

    if actor.rol == Rol.presidente:
        return consulta

    if actor.rol == Rol.responsable and actor.estancia_id is not None:
        return consulta.where(Bitacora.estancia_id == actor.estancia_id)

    if actor.rol == Rol.asistente and (
        tiene_permiso(db, actor, PERMISO_CREAR)
        or tiene_permiso(db, actor, PERMISO_EDITAR)
    ):
        return consulta.where(Bitacora.creado_por_id == actor.id)

    raise HTTPException(403, "Sin permiso para consultar bitácoras")


def autorizar_escritura(db: Db, actor: Usuario, permiso: str) -> None:
    if actor.rol == Rol.responsable:
        return
    if actor.rol == Rol.asistente and tiene_permiso(db, actor, permiso):
        return
    raise HTTPException(403, "Sin permiso para esta operación")


def auditar_bitacora(
    db: Db,
    actor: Usuario,
    bitacora_id: UUID,
    operacion: OperacionAuditoria,
    ahora: datetime,
    nuevos: dict,
    anteriores: dict | None = None,
) -> None:
    db.add(
        Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=operacion,
            tabla=Bitacora.__tablename__,
            clave_registro={"id": str(bitacora_id)},
            ocurrido_en=ahora,
            valores_anteriores=anteriores,
            valores_nuevos=nuevos,
            request_id=str(uuid4()),
        )
    )


@router.get("", response_model=list[BitacoraLectura])
def listar_bitacoras(
    usuario: UsuarioActual,
    db: Db,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = (
        consulta_visible(db, usuario)
        .order_by(Bitacora.creado_en.desc(), Bitacora.id.desc())
        .offset(offset)
        .limit(limite)
    )
    return db.scalars(consulta).all()


@router.get("/{bitacora_id}", response_model=BitacoraLectura)
def obtener_bitacora(bitacora_id: UUID, usuario: UsuarioActual, db: Db):
    bitacora = db.scalar(
        consulta_visible(db, usuario).where(Bitacora.id == bitacora_id)
    )
    if bitacora is None:
        raise HTTPException(404, "Bitácora no encontrada")
    return bitacora


@router.post("", status_code=201)
def crear_bitacora(
    datos: BitacoraAlta, usuario: UsuarioActual, db: Db, response: Response
) -> BitacoraLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_escritura(db, actor, PERMISO_CREAR)

    asistencia = db.scalar(
        select(Asistencia)
        .where(
            Asistencia.id == datos.asistencia_id,
            Asistencia.usuario_id == actor.id,
            Asistencia.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if asistencia is None:
        raise HTTPException(404, "Asistencia no encontrada")

    # Las fechas de asistencia y bitácora se guardan en UTC sin zona.
    ahora = datetime.now(UTC).replace(tzinfo=None)
    creado_en = (
        datos.creado_en.astimezone(UTC).replace(tzinfo=None) if datos.creado_en else ahora
    )
    fecha_turno = asistencia.inicio_programado.replace(tzinfo=UTC).astimezone(ZONA).date()
    titulo = datos.titulo or f"Bitácora del {fecha_turno:%d/%m/%Y}"

    existente = db.scalar(select(Bitacora).where(Bitacora.asistencia_id == asistencia.id))
    if existente is not None:
        if (
            existente.id == datos.id and existente.creado_por_id == actor.id
            and existente.titulo == titulo and existente.contenido == datos.contenido
            and (datos.creado_en is None or existente.creado_en == creado_en)
        ):
            response.status_code = 200
            return BitacoraLectura.model_validate(existente)
        raise HTTPException(409, "Ya existe una bitácora distinta para esa asistencia")

    if creado_en > ahora or not (
        asistencia.inicio_programado <= creado_en <= asistencia.fin_programado + VENTANA_BITACORA
    ):
        raise HTTPException(409, "Fuera de la ventana para crear la bitácora")

    consulta = (
        insert(Bitacora)
        .values(
            id=datos.id or uuid4(),
            estancia_id=asistencia.estancia_id,
            creado_por_id=actor.id,
            asistencia_id=asistencia.id,
            titulo=titulo,
            contenido=datos.contenido,
            creado_en=creado_en,
        )
        .on_conflict_do_nothing()
        .returning(Bitacora)
    )
    bitacora = db.scalar(consulta)
    if bitacora is None:
        raise HTTPException(409, "Ya existe una bitácora para esa asistencia o ese ID")

    auditar_bitacora(
        db,
        actor,
        bitacora.id,
        OperacionAuditoria.insert,
        ahora,
        {
            "asistencia_id": bitacora.asistencia_id,
            "estancia_id": bitacora.estancia_id,
            "titulo": bitacora.titulo,
            "contenido": bitacora.contenido,
        },
    )
    respuesta = BitacoraLectura.model_validate(bitacora)
    db.commit()
    return respuesta


@router.patch("/{bitacora_id}")
def editar_bitacora(
    bitacora_id: UUID, datos: BitacoraEdicion, usuario: UsuarioActual, db: Db
) -> BitacoraLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_escritura(db, actor, PERMISO_EDITAR)

    bitacora = db.scalar(
        select(Bitacora)
        .where(
            Bitacora.id == bitacora_id,
            Bitacora.creado_por_id == actor.id,
            Bitacora.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if bitacora is None:
        raise HTTPException(404, "Bitácora no encontrada")

    ahora = datetime.now(UTC).replace(tzinfo=None)
    if ahora > bitacora.creado_en + VENTANA_BITACORA:
        raise HTTPException(409, "Fuera de la ventana para editar la bitácora")

    anteriores = {}
    nuevos = {}
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        anterior = getattr(bitacora, campo)
        if anterior != valor:
            anteriores[campo] = anterior
            nuevos[campo] = valor
            setattr(bitacora, campo, valor)

    if nuevos:
        auditar_bitacora(
            db, actor, bitacora.id, OperacionAuditoria.update, ahora, nuevos, anteriores
        )

    respuesta = BitacoraLectura.model_validate(bitacora)
    db.commit()
    return respuesta