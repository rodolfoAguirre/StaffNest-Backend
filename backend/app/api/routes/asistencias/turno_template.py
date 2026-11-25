from datetime import UTC, datetime, time
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select, update

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.permiso import Permiso
from app.models.turno_template import TurnoTemplate
from app.models.usuario import Rol, Usuario
from app.models.usuario_permiso import UsuarioPermiso


router = APIRouter(prefix="/api/v1/turno-templates", tags=["Plantillas de turno"])

Nombre = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=TurnoTemplate.__table__.c.nombre.type.length,
    ),
]
Minutos = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]


class TurnoAlta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Nombre
    hora_inicio: time
    hora_fin: time
    tolerancia_inicio: Minutos
    tolerancia_fin: Minutos

    @model_validator(mode="after")
    def validar_horario(self):
        if self.hora_inicio.tzinfo is not None or self.hora_fin.tzinfo is not None:
            raise ValueError("Usa horas locales sin zona horaria")
        if self.hora_inicio == self.hora_fin:
            raise ValueError("Las horas de inicio y fin deben ser distintas")
        return self


class TurnoEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Nombre | None = None
    hora_inicio: time | None = None
    hora_fin: time | None = None
    tolerancia_inicio: Minutos | None = None
    tolerancia_fin: Minutos | None = None

    @model_validator(mode="after")
    def validar_campos(self):
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo")
        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Los campos enviados deben tener valor")
        return self


class TurnoLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    estancia_id: int
    nombre: str
    hora_inicio: time
    hora_fin: time
    tolerancia_inicio: int
    tolerancia_fin: int


def autorizar_turnos(db: Db, actor: Usuario, permiso: str) -> None:
    if actor.estancia_id is None:
        raise HTTPException(403, "Se requiere una estancia asignada")
    if actor.rol == Rol.responsable:
        return
    if actor.rol == Rol.asistente:
        concedido = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == actor.id,
                Permiso.clave == permiso,
            )
        )
        if concedido is not None:
            return
    raise HTTPException(403, "Sin permiso para esta operación")


def plantilla_para_escritura(db: Db, actor: Usuario, plantilla_id: int) -> TurnoTemplate:
    plantilla = db.scalar(
        select(TurnoTemplate)
        .where(
            TurnoTemplate.id == plantilla_id,
            TurnoTemplate.estancia_id == actor.estancia_id,
        )
        .with_for_update()
    )
    if plantilla is None:
        raise HTTPException(404, "Plantilla de turno no encontrada")
    return plantilla


def auditar(
    db: Db,
    actor: Usuario,
    request_id: str,
    operacion: OperacionAuditoria,
    tabla: str,
    registro_id: int,
    anteriores: dict | None,
    nuevos: dict | None,
) -> None:
    db.add(Auditoria(
        actor_usuario_id=actor.id,
        actor_identificador=actor.correo,
        request_id=request_id,
        operacion=operacion,
        tabla=tabla,
        clave_registro={"id": registro_id},
        ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
        valores_anteriores=anteriores,
        valores_nuevos=nuevos,
    ))


@router.get("", response_model=list[TurnoLectura])
def listar_turnos(usuario: UsuarioActual, db: Db):
    autorizar_turnos(db, usuario, "turno_template.ver")
    return db.scalars(
        select(TurnoTemplate)
        .where(TurnoTemplate.estancia_id == usuario.estancia_id)
        .order_by(TurnoTemplate.nombre, TurnoTemplate.id)
    ).all()


@router.post("", status_code=201)
def crear_turno(datos: TurnoAlta, usuario: UsuarioActual, db: Db) -> TurnoLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_turnos(db, actor, "turno_template.crear")

    plantilla = TurnoTemplate(estancia_id=actor.estancia_id, **datos.model_dump())
    db.add(plantilla)
    db.flush()

    resultado = TurnoLectura.model_validate(plantilla)
    auditar(
        db, actor, str(uuid4()), OperacionAuditoria.insert,
        TurnoTemplate.__tablename__, plantilla.id,
        None, resultado.model_dump(mode="json"),
    )
    db.commit()
    return resultado


@router.patch("/{plantilla_id}")
def editar_turno(
    plantilla_id: int, datos: TurnoEdicion, usuario: UsuarioActual, db: Db
) -> TurnoLectura:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_turnos(db, actor, "turno_template.editar")
    plantilla = plantilla_para_escritura(db, actor, plantilla_id)

    cambios = datos.model_dump(exclude_unset=True)
    inicio = cambios.get("hora_inicio", plantilla.hora_inicio)
    fin = cambios.get("hora_fin", plantilla.hora_fin)
    if inicio.tzinfo is not None or fin.tzinfo is not None or inicio == fin:
        raise HTTPException(422, "Se requieren dos horas locales distintas")

    anterior = TurnoLectura.model_validate(plantilla)
    for campo, valor in cambios.items():
        setattr(plantilla, campo, valor)

    resultado = TurnoLectura.model_validate(plantilla)
    if resultado != anterior:
        auditar(
            db, actor, str(uuid4()), OperacionAuditoria.update,
            TurnoTemplate.__tablename__, plantilla.id,
            anterior.model_dump(mode="json"), resultado.model_dump(mode="json"),
        )
    db.commit()
    return resultado


@router.delete("/{plantilla_id}", status_code=204)
def eliminar_turno(plantilla_id: int, usuario: UsuarioActual, db: Db) -> Response:
    actor = actor_para_escritura(db, usuario.id)
    autorizar_turnos(db, actor, "turno_template.eliminar")
    plantilla = plantilla_para_escritura(db, actor, plantilla_id)
    anterior = TurnoLectura.model_validate(plantilla).model_dump(mode="json")
    request_id = str(uuid4())

    # P13: limpiar solo la referencia. La asistencia conserva sus datos copiados.
    for modelo in (Usuario, Asistencia):
        ids = db.scalars(
            update(modelo)
            .where(modelo.turno_template_id == plantilla_id)
            .values(turno_template_id=None)
            .returning(modelo.id)
        ).all()
        for registro_id in ids:
            auditar(
                db, actor, request_id, OperacionAuditoria.update,
                modelo.__tablename__, registro_id,
                {"turno_template_id": plantilla_id}, {"turno_template_id": None},
            )

    db.delete(plantilla)
    auditar(
        db, actor, request_id, OperacionAuditoria.delete,
        TurnoTemplate.__tablename__, plantilla_id, anterior, None,
    )
    db.commit()
    return Response(status_code=204)