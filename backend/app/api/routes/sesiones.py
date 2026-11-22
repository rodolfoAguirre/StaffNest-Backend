import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from threading import BoundedSemaphore
from typing import Annotated, Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.auditoria import Auditoria, OperacionAuditoria
from app.models.sesion import Sesion
from app.models.usuario import EstatusUsuario, Rol, Usuario

logger = logging.getLogger("staffnest.auth")
# Los fallos solo cuentan dentro de esta ventana, despues se reinician
VENTANA_FALLOS = timedelta(minutes=15)
# Cuanto espera un login por un cupo de Argon2 antes de dar 503
ESPERA_VERIFICACION = 2  # segundos

MAX_INTENTOS = 5
DURACION_BLOQUEO = timedelta(minutes=15)
# TODO: CONFIRMAR QUE ESTOS ESTATUS SON LOS UNICOS QUE ESTAN PERMITIDOS
ESTATUS_PERMITIDOS = {
    EstatusUsuario.activo,
    EstatusUsuario.en_vacaciones,
    EstatusUsuario.en_permiso,
}


class RutaSesion(APIRoute):
    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def procesar(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError:
                # Evita devolver valores sensibles del cuerpo de la petición.
                raise HTTPException(422, "Datos de sesión inválidos") from None

        return procesar


router = APIRouter(
    prefix="/api/v1/sesiones",
    tags=["Sesiones"],
    route_class=RutaSesion,
)
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher()

_verificaciones = BoundedSemaphore(4)

# Para que el costo computacional no revele que el correo existe
_HASH_DE_PRUEBA = hasher.hash("staffnest-login-hash-de-prueba")

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "staffnest"
JWT_AUDIENCE = "staffnest-api"
DURACION_SESION = timedelta(hours=12)


class ConfiguracionJWT(BaseSettings):
    jwt_secret: SecretStr = Field(min_length=32)


@lru_cache
def configuracion_jwt() -> ConfiguracionJWT:
    return ConfiguracionJWT()


def obtener_db() -> Iterator[Session]:
    # Carga las variables de PostgreSQL al atender una ruta que usa la base.
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        yield db


Db = Annotated[Session, Depends(obtener_db)]
Credenciales = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


class InicioSesion(BaseModel):
    correo: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=1024)


class TokenSesion(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class UsuarioSesion(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    apellido: str
    correo: str
    rol: Rol
    estatus: EstatusUsuario
    estancia_id: int | None


def no_autenticado(
    mensaje: str = "Sesión inválida o expirada",
) -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=mensaje,
        headers={"WWW-Authenticate": "Bearer"},
    )


def ip_cliente(request: Request) -> str | None:
    # Detrás de un proxy, configura uvicorn con
    # --proxy-headers --forwarded-allow-ips=<ip del proxy>
    return request.client.host if request.client else None


def _con_zona(valor: datetime) -> datetime:
    # Evita TypeError si alguna columna llega sin zona horaria.
    return valor if valor.tzinfo is not None else valor.replace(tzinfo=UTC)

def verificar_password(password: SecretStr, password_hash: str) -> bool:
    # Espera un poco en lugar de rechazar al instante
    if not _verificaciones.acquire(timeout=ESPERA_VERIFICACION):
        raise HTTPException(
            status_code=503,
            detail="Servicio ocupado, intenta de nuevo",
            headers={"Retry-After": "5"},
        )

    try:
        return hasher.verify(password_hash, password.get_secret_value())
    except (InvalidHashError, VerificationError):
        return False
    finally:
        _verificaciones.release()


def autenticar_login(db: Session, datos: InicioSesion, ip: str | None) -> Usuario:
    correo = datos.correo.strip().lower()

    fila = db.execute(
        select(Usuario.id, Usuario.password).where(Usuario.correo == correo)
    ).one_or_none()
    usuario_id, hash_original = (fila[0], fila[1]) if fila is not None else (None, None)
    db.rollback()

    coincide = verificar_password(
        datos.password,
        hash_original or _HASH_DE_PRUEBA,
    )

    if usuario_id is None or not hash_original:
        # Rastro del intento, sin registrar el correo (la gente a
        # veces escribe la contraseña en ese campo)
        logger.warning("login_fallido usuario_id=None ip=%s", ip)
        raise no_autenticado("Credenciales inválidas")

    usuario = db.scalar(
        select(Usuario)
        .where(Usuario.id == usuario_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    ahora = datetime.now(UTC)

    if usuario is None or usuario.password != hash_original:
        db.rollback()
        logger.warning("login_fallido usuario_id=%s ip=%s motivo=cambio", usuario_id, ip)
        raise no_autenticado("Credenciales inválidas")

    if usuario.estatus not in ESTATUS_PERMITIDOS:
        db.rollback()
        logger.warning("login_fallido usuario_id=%s ip=%s motivo=estatus", usuario_id, ip)
        raise no_autenticado("Credenciales inválidas")

    if usuario.bloqueado_hasta is not None and _con_zona(usuario.bloqueado_hasta) > ahora:
        db.rollback()
        logger.warning("login_fallido usuario_id=%s ip=%s motivo=bloqueada", usuario_id, ip)
        raise no_autenticado("Credenciales inválidas")

    if not coincide:
        # el contador se reinicia si el último fallo quedó fuera de la ventana.
        if (
            usuario.ultimo_fallo_en is None
            or ahora - _con_zona(usuario.ultimo_fallo_en) > VENTANA_FALLOS
        ):
            usuario.intentos_fallidos = 0

        usuario.intentos_fallidos += 1
        usuario.ultimo_fallo_en = ahora

        bloqueada = usuario.intentos_fallidos >= MAX_INTENTOS
        if bloqueada:
            usuario.intentos_fallidos = 0
            usuario.bloqueado_hasta = ahora + DURACION_BLOQUEO

        db.commit()
        logger.warning("login_fallido usuario_id=%s ip=%s motivo=password", usuario_id, ip)
        if bloqueada:
            logger.warning("cuenta_bloqueada usuario_id=%s ip=%s", usuario_id, ip)
        raise no_autenticado("Credenciales inválidas")

    usuario.intentos_fallidos = 0
    usuario.ultimo_fallo_en = None
    usuario.bloqueado_hasta = None
    # El endpoint confirma estos cambios junto con la sesión y su auditoría
    return usuario


def identidad_token(credenciales: Credenciales) -> tuple[UUID, int]:
    if credenciales is None:
        raise no_autenticado()

    clave = configuracion_jwt().jwt_secret.get_secret_value()
    try:
        claims = jwt.decode(
            credenciales.credentials,
            clave,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["sub", "jti", "iat", "exp", "iss", "aud"]},
        )
        return UUID(claims["jti"]), int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise no_autenticado() from None


IdentidadToken = Annotated[tuple[UUID, int], Depends(identidad_token)]


def usuario_actual(identidad: IdentidadToken, db: Db) -> Usuario:
    jti, usuario_id = identidad
    usuario = db.scalar(
        select(Usuario)
        .join(Sesion, Sesion.usuario_id == Usuario.id)
        .where(
            Sesion.jti == jti,
            Sesion.usuario_id == usuario_id,
            Sesion.expira_en > datetime.now(UTC),
            Sesion.revocada_en.is_(None),
        )
    )
    if usuario is None or usuario.estatus not in ESTATUS_PERMITIDOS:
        raise no_autenticado()
    return usuario


def auditar_sesion(
    db: Session,
    usuario: Usuario,
    jti: UUID,
    operacion: OperacionAuditoria,
    ahora: datetime,
    valores_nuevos: dict[str, Any],
) -> None:
    db.add(
        Auditoria(
            actor_usuario_id=usuario.id,
            actor_identificador=usuario.correo,
            operacion=operacion,
            tabla="sesion",
            clave_registro={"jti": str(jti)},
            # La columna existente de auditoría guarda UTC sin zona horaria.
            ocurrido_en=ahora.replace(tzinfo=None),
            valores_nuevos=valores_nuevos,
            request_id=str(uuid4()),
        )
    )


@router.post("", status_code=201)
def iniciar_sesion(
    datos: InicioSesion, db: Db, request: Request, response: Response
) -> TokenSesion:
    clave = configuracion_jwt().jwt_secret.get_secret_value()
    usuario = autenticar_login(db, datos, ip_cliente(request))

    ahora = datetime.now(UTC).replace(microsecond=0)
    expira_en = ahora + DURACION_SESION
    jti = uuid4()

    db.add(
        Sesion(
            jti=jti,
            usuario_id=usuario.id,
            creada_en=ahora,
            expira_en=expira_en,
        )
    )
    auditar_sesion(
        db,
        usuario,
        jti,
        OperacionAuditoria.insert,
        ahora,
        {"usuario_id": usuario.id, "expira_en": expira_en.isoformat()},
    )

    token = jwt.encode(
        {
            "sub": str(usuario.id),
            "jti": str(jti),
            "iat": ahora,
            "exp": expira_en,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
        },
        clave,
        algorithm=JWT_ALGORITHM,
    )

    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return TokenSesion(access_token=token, expires_at=expira_en)


@router.get("/actual")
def obtener_sesion_actual(
    usuario: Annotated[Usuario, Depends(usuario_actual)],
) -> UsuarioSesion:
    return UsuarioSesion.model_validate(usuario)


@router.delete("/actual", status_code=204)
def cerrar_sesion(identidad: IdentidadToken, db: Db) -> Response:
    jti, usuario_id = identidad
    ahora = datetime.now(UTC)
    usuario = db.get(Usuario, usuario_id)

    if usuario is not None:
        revocada = db.scalar(
            update(Sesion)
            .where(
                Sesion.jti == jti,
                Sesion.usuario_id == usuario_id,
                Sesion.expira_en > ahora,
                Sesion.revocada_en.is_(None),
            )
            .values(revocada_en=ahora)
            .returning(Sesion.jti)
        )

        if revocada is not None:
            auditar_sesion(
                db,
                usuario,
                jti,
                OperacionAuditoria.update,
                ahora,
                {"revocada_en": ahora.isoformat()},
            )

    db.commit()
    return Response(status_code=204)