from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EstatusEntrada(StrEnum):
    a_tiempo = "a_tiempo"
    entrada_temprana = "entrada_temprana"
    entrada_tardia = "entrada_tardia"
    ausente = "ausente"


class Asistencia(Base):
    __tablename__ = "asistencia"
    __table_args__ = (
        CheckConstraint(
            "fin_programado > inicio_programado",
            name="asistencia_orden_programado",
        ),
        CheckConstraint(
            "salida IS NULL OR (entrada IS NOT NULL AND salida >= entrada)",
            name="asistencia_orden_marcas",
        ),
        Index(
            "ix_asistencia_usuario_inicio_programado",
            "usuario_id",
            "inicio_programado",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
    turno_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("turno_template.id")
    )
    nombre_turno: Mapped[str] = mapped_column(String(150))

    # SIEMPRE SE GUARDA EN UTC
    inicio_programado: Mapped[datetime]
    fin_programado: Mapped[datetime]
    tolerancia_inicio: Mapped[int] = mapped_column(server_default=text("0"))
    tolerancia_fin: Mapped[int] = mapped_column(server_default=text("0"))
    task_set_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("task_set_template.id")
    )
    entrada: Mapped[datetime | None]
    estatus_entrada: Mapped[EstatusEntrada | None] = mapped_column(
        Enum(EstatusEntrada, name="estatus_entrada")
    )
    salida: Mapped[datetime | None]
    observaciones: Mapped[str | None] = mapped_column(Text)
