from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.sesion import Sesion
from app.models.usuario import EstatusUsuario, Usuario, Rol


JWT_ALGORITHM = "HS256"
JWT_ISSUER = "staffnest"
JWT_AUDIENCE = "staffnest-api"

# Solamente activo y en permiso puede iniciar sesion
ESTATUS_PERMITIDOS = {
    EstatusUsuario.activo,
    EstatusUsuario.en_permiso,
}

bearer = HTTPBearer(auto_error=False)


class ConfiguracionJWT(BaseSettings):
    jwt_secret: SecretStr = Field(min_length=32)


@lru_cache
def configuracion_jwt() -> ConfiguracionJWT:
    return ConfiguracionJWT()


def obtener_db() -> Iterator[Session]:
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        yield db


Db = Annotated[Session, Depends(obtener_db)]
Credenciales = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def no_autenticado(
    mensaje: str = "Sesión inválida o expirada",
) -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=mensaje,
        headers={"WWW-Authenticate": "Bearer"},
    )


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


UsuarioActual = Annotated[Usuario, Depends(usuario_actual)]


def presidente_actual(usuario: UsuarioActual) -> Usuario:
    if usuario.rol != Rol.presidente:
        raise HTTPException(403, "Se requiere el rol de presidente")
    return usuario


PresidenteActual = Annotated[Usuario, Depends(presidente_actual)]