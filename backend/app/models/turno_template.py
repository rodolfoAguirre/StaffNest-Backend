from datetime import time

from sqlalchemy import ForeignKey, Identity, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TurnoTemplate(Base):
    __tablename__ = "turno_template"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150))
    hora_inicio: Mapped[time]
    hora_fin: Mapped[time]
    tolerancia_inicio: Mapped[int] = mapped_column(server_default=text("0"))
    tolerancia_fin: Mapped[int] = mapped_column(server_default=text("0"))
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
