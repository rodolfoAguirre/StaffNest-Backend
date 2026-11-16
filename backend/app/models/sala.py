from sqlalchemy import ForeignKey, Identity, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Sala(Base):
    __tablename__ = "sala"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150))
    min_personal_requerido: Mapped[int]
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
