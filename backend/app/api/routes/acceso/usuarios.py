from typing import Annotated, Literal
from uuid import uuid4
from datetime import UTC, datetime
from secrets import token_urlsafe

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import Select, select, delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.dependencias import Db, UsuarioActual, ESTATUS_PERMITIDOS
from app.models.usuario import EstatusUsuario, Rol, Usuario
from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.sala import Sala
from app.models.tipo_personal import TipoPersonal
from app.models.turno_template import TurnoTemplate
from app.models.asistencia import Asistencia
from app.models.bitacora import Bitacora
from app.models.estancia import Estancia
from app.models.permiso import Permiso
from app.models.sesion import Sesion
from app.models.tareas import Task
from app.models.usuario_permiso import UsuarioPermiso
from app.password_utils import cupo_argon2, hasher

router = APIRouter(prefix="/api/v1/usuarios", tags=["Usuarios"])

class PerfilEdicion(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    apellido: str | None = Field(default=None, min_length=1, max_length=150)
    correo: str | None = Field(
        default=None, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
    )

    @field_validator("correo", mode="before")
    @classmethod
    def normalizar_correo(cls, valor):
        return valor.strip().lower() if isinstance(valor, str) else valor

    @model_validator(mode="after")
    def validar_edicion(self):
        if not self.model_fields_set:
            raise ValueError("Envía al menos un campo para editar")

        for campo in self.model_fields_set:
            if getattr(self, campo) is None:
                raise ValueError(f"{campo} no admite null")

        return self

class UsuarioLectura(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    apellido: str
    correo: str
    rol: Rol
    estatus: EstatusUsuario
    estancia_id: int | None
    sala_id: int | None
    tipo_personal_id: int | None
    turno_template_id: int | None

class UsuarioEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    apellido: str | None = Field(default=None, min_length=1, max_length=150)
    tipo_personal_id: int | None = Field(default=None, gt=0)
    estatus: EstatusUsuario | None = None
    sala_id: int | None = Field(default=None, gt=0)
    turno_template_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validar_edicion(self):
        if not self.model_fields_set:
            raise ValueError("Envía al menos un campo para editar")

        for campo in ("nombre", "apellido", "estatus"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} no admite null")

        return self

class TurnoDefaultEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # La clave es obligatoria. null quita el turno asignado.
    turno_template_id: int | None = Field(gt=0)


class UsuarioAlta(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    nombre: str = Field(min_length=1, max_length=150)
    apellido: str = Field(min_length=1, max_length=150)
    correo: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    rol: Literal["empleado", "asistente"]


class AltaRespuesta(BaseModel):
    usuario: UsuarioLectura
    password_inicial: str


class UsuarioBaja(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    causa: str = Field(min_length=1, max_length=250)
    detalle: str | None = Field(default=None, max_length=1000)


class UsuarioTraslado(BaseModel):
    model_config = ConfigDict(extra="forbid")
    estancia_destino_id: int = Field(gt=0)


def consulta_usuarios_permitidos(actor: Usuario) -> Select[tuple[Usuario]]:
    consulta = select(Usuario)

    if actor.rol == Rol.presidente:
        return consulta

    if actor.rol == Rol.responsable and actor.estancia_id is not None:
        return consulta.where(Usuario.estancia_id == actor.estancia_id)

    raise HTTPException(status_code=403, detail="Sin permiso para consultar usuarios")


def validar_asignaciones(db: Db, estancia_id: int, cambios: dict) -> None:
    tipo_id = cambios.get("tipo_personal_id")
    if tipo_id is not None and db.get(TipoPersonal, tipo_id) is None:
        raise HTTPException(422, "Tipo de personal inválido")

    for campo, modelo in (
        ("sala_id", Sala),
        ("turno_template_id", TurnoTemplate),
    ):
        valor = cambios.get(campo)
        if valor is None:
            continue

        consulta = select(modelo.id).where(
            modelo.id == valor,
            modelo.estancia_id == estancia_id,
        )
        if db.scalar(consulta.with_for_update(read=True)) is None:
            raise HTTPException(422, f"{campo} inválido para esta estancia")


def guardar_edicion(
    db: Db, actor: Usuario, objetivo: Usuario, cambios: dict
) -> UsuarioLectura:
    actor_identificador = actor.correo
    anteriores = {}
    nuevos = {}

    for campo, valor in cambios.items():
        anterior = getattr(objetivo, campo)
        if anterior != valor:
            anteriores[campo] = anterior
            nuevos[campo] = valor
            setattr(objetivo, campo, valor)

    if nuevos:
        db.add(
            Auditoria(
                actor_usuario_id=actor.id,
                actor_identificador=actor_identificador,
                operacion=OperacionAuditoria.update,
                tabla="usuario",
                clave_registro={"id": objetivo.id},
                ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
                valores_anteriores=anteriores,
                valores_nuevos=nuevos,
                request_id=str(uuid4()),
            )
        )

    respuesta = UsuarioLectura.model_validate(objetivo)
    db.commit()
    return respuesta


def actor_para_escritura(db: Db, actor_id: int) -> Usuario:
    actor = db.scalar(
        select(Usuario)
        .where(Usuario.id == actor_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if actor is None or actor.estatus not in ESTATUS_PERMITIDOS:
        raise HTTPException(401, "Sesión inválida o expirada")
    if actor.estancia_id is None:
        raise HTTPException(403, "Se requiere una estancia asignada")
    return actor


def buscar_personal_para_escritura(
    db: Db,
    actor: Usuario,
    usuario_id: int,
    roles: tuple[Rol, ...],
) -> Usuario:
    objetivo = db.scalar(
        select(Usuario)
        .where(
            Usuario.id == usuario_id,
            Usuario.estancia_id == actor.estancia_id,
            Usuario.rol.in_(roles),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if objetivo is None:
        raise HTTPException(404, "Usuario no encontrado")
    if objetivo.estatus in (EstatusUsuario.baja, EstatusUsuario.transferido):
        raise HTTPException(409, "El estatus actual impide esta operación")
    return objetivo


def personal_administrable(db: Db, actor: Usuario, usuario_id: int) -> Usuario:
    if actor.rol != Rol.responsable:
        raise HTTPException(403, "Se requiere el rol de responsable")

    return buscar_personal_para_escritura(
        db, actor, usuario_id, (Rol.empleado, Rol.asistente)
    )


def auditar_movimiento(
    db: Db, actor: Usuario, objetivo: Usuario, evento: str, datos: dict
) -> None:
    db.add(
        Auditoria(
            actor_usuario_id=actor.id,
            actor_identificador=actor.correo,
            operacion=(
                OperacionAuditoria.insert
                if evento == "alta"
                else OperacionAuditoria.update
            ),
            tabla="usuario",
            clave_registro={"id": objetivo.id},
            ocurrido_en=datetime.now(UTC).replace(tzinfo=None),
            valores_nuevos={"evento": evento, **datos},
            request_id=str(uuid4()),
        )
    )


def retirar_acceso(db: Db, usuario_id: int, ahora: datetime) -> None:
    db.execute(
        update(Sesion)
        .where(Sesion.usuario_id == usuario_id, Sesion.revocada_en.is_(None))
        .values(revocada_en=ahora)
    )
    db.execute(delete(UsuarioPermiso).where(UsuarioPermiso.usuario_id == usuario_id))


def retirar_programacion(
    db: Db, objetivo: Usuario, ahora: datetime
) -> dict:
    en_curso = db.scalar(
        select(Asistencia.id)
        .where(
            Asistencia.usuario_id == objetivo.id,
            Asistencia.entrada.is_not(None),
            Asistencia.salida.is_(None),
        )
        .limit(1)
        .with_for_update()
    )
    if en_curso is not None:
        raise HTTPException(409, "El usuario tiene una asistencia en curso")

    ids = list(db.scalars(
        select(Asistencia.id)
        .where(
            Asistencia.usuario_id == objetivo.id,
            Asistencia.estancia_id == objetivo.estancia_id,
            Asistencia.inicio_programado > ahora.replace(tzinfo=None),
            Asistencia.entrada.is_(None),
            Asistencia.salida.is_(None),
        )
        .order_by(Asistencia.id)
        .with_for_update()
    ))
    if not ids:
        return {"asistencias_retiradas": [], "tareas_retiradas": []}

    bitacora = db.scalar(
        select(Bitacora.id).where(Bitacora.asistencia_id.in_(ids)).limit(1)
    )
    if bitacora is not None:
        raise HTTPException(409, "Una asistencia futura ya tiene bitácora")

    tareas = list(db.scalars(
        delete(Task).where(Task.asistencia_id.in_(ids)).returning(Task.id)
    ))
    db.execute(delete(Asistencia).where(Asistencia.id.in_(ids)))
    return {
        "asistencias_retiradas": ids,
        "tareas_retiradas": [str(tarea_id) for tarea_id in tareas],
    }


def autorizar_alta(db: Db, actor: Usuario, rol: Rol) -> None:
    if actor.rol == Rol.asistente:
        permiso = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == actor.id,
                Permiso.clave == "usuario.crear",
            )
        )
        if rol != Rol.empleado or permiso is None:
            raise HTTPException(403, "Sin permiso para esta alta")
    elif actor.rol != Rol.responsable:
        raise HTTPException(403, "Sin permiso para dar de alta usuarios")

@router.patch("/me", response_model=UsuarioLectura)
def editar_perfil(
    datos: PerfilEdicion,
    usuario: UsuarioActual,
    db: Db,
) -> UsuarioLectura:
    actor = db.scalar(
        select(Usuario)
        .where(Usuario.id == usuario.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if actor is None or actor.estatus not in ESTATUS_PERMITIDOS:
        raise HTTPException(401, "Sesión inválida o expirada")

    cambios = datos.model_dump(exclude_unset=True)

    try:
        return guardar_edicion(db, actor, actor, cambios)
    except IntegrityError as exc:
        db.rollback()
        codigo = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        restriccion = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if codigo == "23505" and restriccion == "usuario_correo_key":
            raise HTTPException(409, "El correo ya está registrado") from exc
        raise


@router.get("", response_model=list[UsuarioLectura])
def listar_usuarios(
    usuario: UsuarioActual,
    db: Db,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    consulta = (
        consulta_usuarios_permitidos(usuario)
        .order_by(Usuario.id)
        .offset(offset)
        .limit(limite)
    )
    return db.scalars(consulta).all()


@router.get("/{usuario_id}", response_model=UsuarioLectura)
def obtener_usuario(usuario_id: int, usuario: UsuarioActual, db: Db):
    consulta = consulta_usuarios_permitidos(usuario).where(Usuario.id == usuario_id)
    encontrado = db.scalar(consulta)

    if encontrado is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    return encontrado


@router.patch("/{usuario_id}", response_model=UsuarioLectura)
def editar_usuario(
    usuario_id: int,
    datos: UsuarioEdicion,
    usuario: UsuarioActual,
    db: Db,
) -> UsuarioLectura:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol == Rol.asistente:
        permiso = db.scalar(
            select(UsuarioPermiso.permiso_id)
            .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
            .where(
                UsuarioPermiso.usuario_id == actor.id,
                Permiso.clave == "usuario.modificar",
            )
        )
        if permiso is None:
            raise HTTPException(403, "Se requiere el permiso usuario.modificar")
    elif actor.rol != Rol.responsable:
        raise HTTPException(403, "Sin permiso para modificar usuarios")

    objetivo = db.scalar(
        select(Usuario)
        .where(
            Usuario.id == usuario_id,
            Usuario.estancia_id == actor.estancia_id,
            Usuario.rol.in_((Rol.empleado, Rol.asistente)),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if objetivo is None:
        raise HTTPException(404, "Usuario no encontrado")

    cambios = datos.model_dump(exclude_unset=True)
    validar_asignaciones(db, actor.estancia_id, cambios)
    return guardar_edicion(db, actor, objetivo, cambios)


@router.patch("/{usuario_id}/turno-default", response_model=UsuarioLectura)
def cambiar_turno_default(
    usuario_id: int,
    datos: TurnoDefaultEdicion,
    usuario: UsuarioActual,
    db: Db,
) -> UsuarioLectura:
    if usuario.id != usuario_id:
        raise HTTPException(403, "Solo puedes cambiar tu propio turno")

    actor = actor_para_escritura(db, usuario.id)
    if actor.rol != Rol.responsable:
        raise HTTPException(403, "Se requiere el rol de responsable")

    cambios = datos.model_dump()
    validar_asignaciones(db, actor.estancia_id, cambios)
    return guardar_edicion(db, actor, actor, cambios)


@router.post("", status_code=201, response_model=AltaRespuesta)
def crear_usuario(
    datos: UsuarioAlta, usuario: UsuarioActual, db: Db, response: Response
):
    actor_id = usuario.id
    rol = Rol(datos.rol)
    correo = datos.correo.lower()

    if usuario.estancia_id is None:
        raise HTTPException(403, "Se requiere una estancia asignada")

    autorizar_alta(db, usuario, rol)
    db.rollback()

    password_inicial = token_urlsafe(24)
    with cupo_argon2():
        password_hash = hasher.hash(password_inicial)

    actor = actor_para_escritura(db, actor_id)
    autorizar_alta(db, actor, rol)

    objetivo = db.scalar(
        insert(Usuario)
        .values(
            nombre=datos.nombre,
            apellido=datos.apellido,
            correo=correo,
            password=password_hash,
            rol=rol,
            estancia_id=actor.estancia_id,
            estatus=EstatusUsuario.activo,
        )
        .on_conflict_do_nothing(index_elements=[Usuario.correo])
        .returning(Usuario)
    )

    evento = "alta"
    if objetivo is None:
        if actor.rol != Rol.responsable:
            raise HTTPException(409, "El correo ya está registrado")

        objetivo = db.scalar(
            select(Usuario)
            .where(
                Usuario.correo == correo,
                Usuario.estancia_id == actor.estancia_id,
                Usuario.estatus == EstatusUsuario.transferido,
                Usuario.rol == rol,
            )
            .with_for_update()
        )
        if objetivo is None:
            raise HTTPException(409, "El correo ya está registrado")

        retirar_acceso(db, objetivo.id, datetime.now(UTC))
        objetivo.nombre = datos.nombre
        objetivo.apellido = datos.apellido
        objetivo.password = password_hash
        objetivo.estatus = EstatusUsuario.activo
        objetivo.intentos_fallidos = 0
        objetivo.ultimo_fallo_en = None
        objetivo.bloqueado_hasta = None
        evento = "reingreso"

    auditar_movimiento(
        db, actor, objetivo, evento,
        {"estancia_id": actor.estancia_id, "rol": rol.value},
    )
    resultado = AltaRespuesta(
        usuario=UsuarioLectura.model_validate(objetivo),
        password_inicial=password_inicial,
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    if evento == "reingreso":
        response.status_code = 200
    return resultado

@router.post("/{usuario_id}/baja", status_code=204)
def dar_baja(
    usuario_id: int, datos: UsuarioBaja, usuario: UsuarioActual, db: Db
) -> Response:
    actor = actor_para_escritura(db, usuario.id)
    objetivo = personal_administrable(db, actor, usuario_id)
    ahora = datetime.now(UTC)

    programacion = retirar_programacion(db, objetivo, ahora)
    retirar_acceso(db, objetivo.id, ahora)
    objetivo.estatus = EstatusUsuario.baja

    auditar_movimiento(
        db, actor, objetivo, "baja",
        {
            "estancia_id": objetivo.estancia_id,
            "causa": datos.causa,
            "detalle": datos.detalle,
            **programacion,
        },
    )
    db.commit()
    return Response(status_code=204)


@router.post("/{usuario_id}/traslado", status_code=204)
def trasladar_usuario(
    usuario_id: int, datos: UsuarioTraslado, usuario: UsuarioActual, db: Db
) -> Response:
    actor = actor_para_escritura(db, usuario.id)
    objetivo = personal_administrable(db, actor, usuario_id)
    origen_id = objetivo.estancia_id

    if datos.estancia_destino_id == origen_id:
        raise HTTPException(422, "La estancia destino debe ser distinta")

    destino_id = db.scalar(
        select(Estancia.id)
        .where(
            Estancia.id == datos.estancia_destino_id,
            Estancia.activo.is_(True),
        )
        .with_for_update(read=True)
    )
    if destino_id is None:
        raise HTTPException(422, "Estancia destino inválida o inactiva")

    ahora = datetime.now(UTC)
    programacion = retirar_programacion(db, objetivo, ahora)
    retirar_acceso(db, objetivo.id, ahora)

    objetivo.estancia_id = destino_id
    objetivo.estatus = EstatusUsuario.transferido
    objetivo.sala_id = None
    objetivo.turno_template_id = None

    auditar_movimiento(
        db, actor, objetivo, "traslado",
        {"origen_id": origen_id, "destino_id": destino_id, **programacion},
    )
    db.commit()
    return Response(status_code=204)
