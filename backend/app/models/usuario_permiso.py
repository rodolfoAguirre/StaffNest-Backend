from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UsuarioPermiso(Base):
    __tablename__ = "usuario_permiso"

    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuario.id"),
        primary_key=True,
    )
    permiso_id: Mapped[int] = mapped_column(
        ForeignKey("permiso.id"),
        primary_key=True,
    )
