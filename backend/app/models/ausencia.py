from datetime import date
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Identity, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TipoAusencia(StrEnum):
    permiso = "permiso"
    vacaciones = "vacaciones"


class Ausencia(Base):
    __tablename__ = "ausencia"
    __table_args__ = (
        CheckConstraint(
            "fecha_fin >= fecha_inicio",
            name="ausencia_orden_fechas",
        ),
        Index(
            "ix_ausencia_usuario_fechas",
            "usuario_id",
            "fecha_inicio",
            "fecha_fin",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    tipo: Mapped[TipoAusencia] = mapped_column(Enum(TipoAusencia, name="tipo_ausencia"))
    fecha_inicio: Mapped[date]
    fecha_fin: Mapped[date]
    solicitud_id: Mapped[UUID | None] = mapped_column(ForeignKey("solicitud.id"))
