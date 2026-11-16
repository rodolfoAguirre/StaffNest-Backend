"""CONTIENE TODAS LAS TABLAS RELACIONADAS CON SOLICITUD (2 TABLAS)"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Enum, ForeignKey, Identity, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EstatusSolicitud(StrEnum):
    pendiente = "pendiente"
    aprobada = "aprobada"
    rechazada = "rechazada"
    cancelada = "cancelada"


class TipoSolicitud(Base):
    __tablename__ = "tipo_solicitud"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(50), unique=True)


class Solicitud(Base):
    __tablename__ = "solicitud"
    __table_args__ = (
        Index("ix_solicitud_usuario_creada_en", "usuario_id", "creada_en"),
        Index("ix_solicitud_estatus_creada_en", "estatus", "creada_en"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    tipo_solicitud_id: Mapped[int] = mapped_column(ForeignKey("tipo_solicitud.id"))
    estatus: Mapped[EstatusSolicitud] = mapped_column(
        Enum(EstatusSolicitud, name="estatus_solicitud"),
        server_default="pendiente",
    )
    motivo: Mapped[str] = mapped_column(Text)
    detalles: Mapped[Any] = mapped_column(JSON, nullable=False)
    creada_en: Mapped[datetime]
    resuelta_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    resuelta_en: Mapped[datetime | None]
    comentario_resolucion: Mapped[str | None] = mapped_column(Text)
