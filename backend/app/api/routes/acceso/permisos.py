from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, delete
from sqlalchemy.dialects.postgresql import insert
from datetime import UTC, datetime
from uuid import uuid4

from app.dependencias import Db, UsuarioActual
from app.models.permiso import Permiso
from app.models.usuario import Rol, Usuario
from app.models.usuario_permiso import UsuarioPermiso
from app.models.auditoria import Auditoria, OperacionAuditoria


router = APIRouter(prefix="/api/v1", tags=["Permisos"])


class PermisoLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    clave: str
    descripcion: str


@router.get("/permisos", response_model=list[PermisoLectura])
def listar_catalogo_permisos(usuario: UsuarioActual, db: Db):
    if usuario.rol not in (Rol.responsable, Rol.presidente):
        raise HTTPException(403, "Sin permiso para consultar el catálogo")

    consulta = select(Permiso).order_by(Permiso.clave)
    return db.scalars(consulta).all()

# Asistente sin permisos devuelve 200 (considerar en app),
@router.get("/usuarios/{usuario_id}/permisos", response_model=list[PermisoLectura])
def listar_permisos_asistente(usuario_id: int, usuario: UsuarioActual, db: Db):
    consulta = (
        select(Usuario.id, Permiso)
        .select_from(Usuario)
        .outerjoin(UsuarioPermiso, UsuarioPermiso.usuario_id == Usuario.id)
        .outerjoin(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
        .where(Usuario.id == usuario_id, Usuario.rol == Rol.asistente)
        .order_by(Permiso.clave)
    )

    if usuario.rol == Rol.asistente:
        if usuario_id != usuario.id:
            raise HTTPException(403, "Solo puedes consultar tus propios permisos")
    elif usuario.rol == Rol.responsable:
        if usuario.estancia_id is None:
            raise HTTPException(403, "El responsable no tiene una estancia asignada")
        consulta = consulta.where(Usuario.estancia_id == usuario.estancia_id)
    elif usuario.rol != Rol.presidente:
        raise HTTPException(403, "Sin permiso para consultar concesiones")

    filas = db.execute(consulta).all()
    if not filas:
        raise HTTPException(404, "Asistente no encontrado")

    return [permiso for _, permiso in filas if permiso is not None]



def obtener_permiso_delegable(
    usuario_id: int, clave: str, responsable: Usuario, db: Db
) -> int:
    if responsable.rol != Rol.responsable or responsable.estancia_id is None:
        raise HTTPException(403, "Sin permiso para gestionar concesiones")

    asistente_id = db.scalar(
        select(Usuario.id)
        .where(
            Usuario.id == usuario_id,
            Usuario.rol == Rol.asistente,
            Usuario.estancia_id == responsable.estancia_id,
        )
        .with_for_update()
    )
    if asistente_id is None:
        raise HTTPException(404, "Asistente no encontrado")

    permiso_id = db.scalar(select(Permiso.id).where(Permiso.clave == clave))
    if permiso_id is None:
        raise HTTPException(404, "Permiso no encontrado")

    return permiso_id


def auditar_concesion(
    db: Db,
    actor: Usuario,
    usuario_id: int,
    permiso_id: int,
    clave: str,
    operacion: OperacionAuditoria,
) -> None:
    datos = {"usuario_id": usuario_id, "permiso_id": permiso_id, "clave": clave}
    db.add(
        Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=operacion,
            tabla="usuario_permiso",
            clave_registro={"usuario_id": usuario_id, "permiso_id": permiso_id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_nuevos=datos if operacion == OperacionAuditoria.insert else None,
            valores_anteriores=datos if operacion == OperacionAuditoria.delete else None,
            request_id=str(uuid4()),
        )
    )


@router.put("/usuarios/{usuario_id}/permisos/{clave}", status_code=204)
def conceder_permiso(
    usuario_id: int, clave: str, usuario: UsuarioActual, db: Db
) -> Response:
    permiso_id = obtener_permiso_delegable(usuario_id, clave, usuario, db)

    insertado = db.scalar(
        insert(UsuarioPermiso)
        .values(usuario_id=usuario_id, permiso_id=permiso_id)
        .on_conflict_do_nothing(
            index_elements=[UsuarioPermiso.usuario_id, UsuarioPermiso.permiso_id]
        )
        .returning(UsuarioPermiso.permiso_id)
    )
    if insertado is not None:
        auditar_concesion(
            db, usuario, usuario_id, permiso_id, clave, OperacionAuditoria.insert
        )

    db.commit()
    return Response(status_code=204)


@router.delete("/usuarios/{usuario_id}/permisos/{clave}", status_code=204)
def retirar_permiso(
    usuario_id: int, clave: str, usuario: UsuarioActual, db: Db
) -> Response:
    permiso_id = obtener_permiso_delegable(usuario_id, clave, usuario, db)

    eliminado = db.scalar(
        delete(UsuarioPermiso)
        .where(
            UsuarioPermiso.usuario_id == usuario_id,
            UsuarioPermiso.permiso_id == permiso_id,
        )
        .returning(UsuarioPermiso.permiso_id)
    )
    if eliminado is not None:
        auditar_concesion(
            db, usuario, usuario_id, permiso_id, clave, OperacionAuditoria.delete
        )

    db.commit()
    return Response(status_code=204)