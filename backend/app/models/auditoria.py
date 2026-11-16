from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, BigInteger, Enum, ForeignKey, Identity, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class OperacionAuditoria(StrEnum):
    insert = "insert"
    update = "update"
    delete = "delete"


class Auditoria(Base):
    __tablename__ = "auditoria"
    __table_args__ = (
        Index("ix_auditoria_actor_ocurrido_en", "actor_usuario_id", "ocurrido_en"),
        Index("ix_auditoria_tabla_ocurrido_en", "tabla", "ocurrido_en"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    actor_identificador: Mapped[str] = mapped_column(String(254))
    operacion: Mapped[OperacionAuditoria] = mapped_column(
        Enum(OperacionAuditoria, name="operacion_auditoria")
    )
    tabla: Mapped[str] = mapped_column(String(100))
    clave_registro: Mapped[Any] = mapped_column(JSON, nullable=False)
    ocurrido_en: Mapped[datetime]
    valores_anteriores: Mapped[Any | None] = mapped_column(JSON(none_as_null=True))
    valores_nuevos: Mapped[Any | None] = mapped_column(JSON(none_as_null=True))
    request_id: Mapped[str | None] = mapped_column(String(100), index=True)
