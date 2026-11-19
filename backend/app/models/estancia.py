from sqlalchemy import Identity, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import CheckConstraint
from sqlalchemy.dialects.postgresql import DOUBLE_PRECISION

from app.db.base import Base


class Estancia(Base):
    __tablename__ = "estancia"
    __table_args__ = (
        CheckConstraint(
            "latitud BETWEEN -90 AND 90",
            name="estancia_latitud_valida",
        ),
        CheckConstraint(
            "longitud BETWEEN -180 AND 180",
            name="estancia_longitud_valida",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150))
    latitud: Mapped[float] = mapped_column(DOUBLE_PRECISION(), nullable=False)
    longitud: Mapped[float] = mapped_column(DOUBLE_PRECISION(), nullable=False)
    calle: Mapped[str | None] = mapped_column(String(150))
    numero_exterior: Mapped[str | None] = mapped_column(String(20))
    colonia: Mapped[str | None] = mapped_column(String(150))
    codigo_postal: Mapped[str | None] = mapped_column(String(10))
    ciudad: Mapped[str | None] = mapped_column(String(150))
    municipio: Mapped[str | None] = mapped_column(String(150))
    estado: Mapped[str | None] = mapped_column(String(100))
    activo: Mapped[bool]
