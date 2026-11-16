from sqlalchemy import Identity, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Estancia(Base):
    __tablename__ = "estancia"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150))
    calle: Mapped[str | None] = mapped_column(String(150))
    numero_exterior: Mapped[str | None] = mapped_column(String(20))
    colonia: Mapped[str | None] = mapped_column(String(150))
    codigo_postal: Mapped[str | None] = mapped_column(String(10))
    ciudad: Mapped[str | None] = mapped_column(String(150))
    municipio: Mapped[str | None] = mapped_column(String(150))
    estado: Mapped[str | None] = mapped_column(String(100))
    activo: Mapped[bool]
