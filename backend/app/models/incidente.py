"""CONTIENE TODAS LAS TABLAS RELACIONADAS CON INCIDENTE (2 TABLAS)"""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Identity, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EstatusIncidente(StrEnum):
    abierto = "abierto"
    en_revision = "en_revision"
    resuelto = "resuelto"
    descartado = "descartado"


class TipoIncidente(Base):
    __tablename__ = "tipo_incidente"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(50), unique=True)


class Incidente(Base):
    __tablename__ = "incidente"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    usuario_reportado_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuario.id")
    )
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
    reportado_por_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    tipo_incidente_id: Mapped[int] = mapped_column(ForeignKey("tipo_incidente.id"))
    estatus: Mapped[EstatusIncidente | None] = mapped_column(
        Enum(EstatusIncidente, name="estatus_incidente")
    )
    titulo: Mapped[str] = mapped_column(String(150))
    descripcion: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[datetime]
    sala_id: Mapped[int | None] = mapped_column(ForeignKey("sala.id"))
    resuelto_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    resuelto_en: Mapped[datetime | None]
    resolucion: Mapped[str | None] = mapped_column(Text)
