from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Bitacora(Base):
    __tablename__ = "bitacora"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
    creado_por_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    asistencia_id: Mapped[int] = mapped_column(
        ForeignKey("asistencia.id"),
        unique=True,
    )
    titulo: Mapped[str] = mapped_column(String(150))
    contenido: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[datetime]
