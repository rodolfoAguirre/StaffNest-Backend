from sqlalchemy import Identity, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Permiso(Base):
    __tablename__ = "permiso"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    clave: Mapped[str] = mapped_column(String(100), unique=True)
    descripcion: Mapped[str] = mapped_column(Text)
