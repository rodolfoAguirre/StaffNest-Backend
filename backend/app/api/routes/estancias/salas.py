from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select, delete, or_
from sqlalchemy.exc import IntegrityError
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from app.dependencias import Db, UsuarioActual
from app.models.estancia import Estancia
from app.models.permiso import Permiso
from app.models.tareas import Task
from app.models.sala import Sala
from app.models.usuario import Rol, Usuario
from app.models.usuario_permiso import UsuarioPermiso
from app.models.incidente import Incidente
from app.api.routes.acceso.usuarios import actor_para_escritura
from app.models.auditoria import Auditoria, OperacionAuditoria

router = APIRouter(prefix="/api/v1", tags=["Salas"])


NombreSala = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=150),
]
MinimoPersonal = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]


class SalaLectura(BaseModel):
    id: int
    nombre: str


class SalaAdministrativa(SalaLectura):
    min_personal_requerido: int


class CrearSala(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: NombreSala
    min_personal_requerido: MinimoPersonal



class EditarSala(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: NombreSala | None = None
    min_personal_requerido: MinimoPersonal | None = None

    @model_validator(mode="after")
    def validar_cambios(self):
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo para actualizar")
        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Los campos enviados deben tener un valor")
        return self


def actor_para_salas(db: Db, usuario_id: int, permiso: str) -> Usuario:
    actor = actor_para_escritura(db, usuario_id)
    if actor.rol == Rol.responsable:
        return actor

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
            return actor

    raise HTTPException(403, "Sin permiso para esta operación")


def sala_para_escritura(db: Db, actor: Usuario, sala_id: int) -> Sala:
    sala = db.scalar(
        select(Sala)
        .where(Sala.id == sala_id, Sala.estancia_id == actor.estancia_id)
        .with_for_update()
    )
    if sala is None:
        raise HTTPException(404, "Sala no encontrada")
    return sala


def datos_sala(sala: Sala) -> dict:
    return {
        "id": sala.id,
        "estancia_id": sala.estancia_id,
        "nombre": sala.nombre,
        "min_personal_requerido": sala.min_personal_requerido,
    }


def auditar_sala(
    db: Db,
    actor: Usuario,
    sala_id: int,
    operacion: OperacionAuditoria,
    anteriores: dict | None,
    nuevos: dict | None,
) -> None:
    db.add(
        Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=operacion,
            tabla="sala",
            clave_registro={"id": sala_id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_anteriores=anteriores,
            valores_nuevos=nuevos,
            request_id=str(uuid4()),
        )
    )


@router.get(
    "/estancias/{estancia_id}/salas",
    response_model=list[SalaAdministrativa | SalaLectura],
)
def listar_salas(estancia_id: int, usuario: UsuarioActual, db: Db):
    if usuario.rol != Rol.presidente and usuario.estancia_id != estancia_id:
        raise HTTPException(404, "Estancia no encontrada")

    if usuario.rol == Rol.asistente:
        permiso = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == usuario.id,
                Permiso.clave == "sala.ver",
            )
        )
        if permiso is None:
            raise HTTPException(403, "Se requiere el permiso sala.ver")
    elif usuario.rol not in (Rol.empleado, Rol.responsable, Rol.presidente):
        raise HTTPException(403, "Sin permiso para consultar salas")

    if db.get(Estancia, estancia_id) is None:
        raise HTTPException(404, "Estancia no encontrada")

    columnas = [Sala.id, Sala.nombre]
    if usuario.rol != Rol.empleado:
        columnas.append(Sala.min_personal_requerido)

    consulta = (
        select(*columnas)
        .where(Sala.estancia_id == estancia_id)
        .order_by(Sala.nombre, Sala.id)
    )
    return db.execute(consulta).mappings().all()


@router.post("/estancias/{estancia_id}/salas", status_code=201)
def crear_sala(
    estancia_id: int, datos: CrearSala, usuario: UsuarioActual, db: Db
) -> SalaAdministrativa:
    actor = actor_para_salas(db, usuario.id, "sala.crear")
    if estancia_id != actor.estancia_id:
        raise HTTPException(404, "Estancia no encontrada")

    sala = Sala(estancia_id=estancia_id, **datos.model_dump())
    db.add(sala)
    db.flush()  # PostgreSQL ya asignó el ID; la transacción sigue abierta.

    nuevos = datos_sala(sala)
    respuesta = SalaAdministrativa(
        id=sala.id,
        nombre=sala.nombre,
        min_personal_requerido=sala.min_personal_requerido,
    )
    auditar_sala(db, actor, sala.id, OperacionAuditoria.insert, None, nuevos)
    db.commit()
    return respuesta


@router.patch("/salas/{sala_id}")
def editar_sala(
    sala_id: int, datos: EditarSala, usuario: UsuarioActual, db: Db
) -> SalaAdministrativa:
    actor = actor_para_salas(db, usuario.id, "sala.editar")
    sala = sala_para_escritura(db, actor, sala_id)
    anteriores = datos_sala(sala)

    for campo, valor in datos.model_dump(exclude_unset=True).items():
        setattr(sala, campo, valor)

    nuevos = datos_sala(sala)
    if anteriores != nuevos:
        auditar_sala(db, actor, sala.id, OperacionAuditoria.update, anteriores, nuevos)

    respuesta = SalaAdministrativa(
        id=sala.id,
        nombre=sala.nombre,
        min_personal_requerido=sala.min_personal_requerido,
    )
    db.commit()
    return respuesta


@router.delete("/salas/{sala_id}", status_code=204)
def eliminar_sala(sala_id: int, usuario: UsuarioActual, db: Db) -> Response:
    actor = actor_para_salas(db, usuario.id, "sala.eliminar")
    sala = sala_para_escritura(db, actor, sala_id)

    en_uso = db.scalar(
        select(
            or_(
                select(Usuario.id).where(Usuario.sala_id == sala_id).exists(),
                select(Task.id).where(Task.sala_id == sala_id).exists(),
                select(Incidente.id).where(Incidente.sala_id == sala_id).exists(),
            )
        )
    )

    if en_uso:
        raise HTTPException(409, "La sala tiene personal, tareas o incidentes asociados")

    anteriores = datos_sala(sala)
    try:
        db.execute(delete(Sala).where(Sala.id == sala_id))
        auditar_sala(db, actor, sala_id, OperacionAuditoria.delete, anteriores, None)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # PostgreSQL: foreign_key_violation (psycopg 3 o psycopg2).
        codigo = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if codigo == "23503":
            raise HTTPException(409, "La sala tiene registros asociados") from exc
        raise

    return Response(status_code=204)