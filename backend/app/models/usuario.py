from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, Identity, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Rol(StrEnum):
    presidente = "presidente"
    responsable = "responsable"
    asistente = "asistente"
    empleado = "empleado"


class EstatusUsuario(StrEnum):
    activo = "activo"
    baja = "baja"
    transferido = "transferido"
    en_vacaciones = "en_vacaciones"
    en_permiso = "en_permiso"


class Usuario(Base):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150))
    apellido: Mapped[str] = mapped_column(String(150))
    correo: Mapped[str] = mapped_column(String(254), unique=True)
    password: Mapped[str] = mapped_column(String(255))
    rol: Mapped[Rol] = mapped_column(Enum(Rol, name="rol"))
    tipo_personal_id: Mapped[int | None] = mapped_column(ForeignKey("tipo_personal.id"))
    estatus: Mapped[EstatusUsuario] = mapped_column(
        Enum(EstatusUsuario, name="estatus_usuario")
    )
    estancia_id: Mapped[int | None] = mapped_column(ForeignKey("estancia.id"))
    sala_id: Mapped[int | None] = mapped_column(ForeignKey("sala.id"))
    turno_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("turno_template.id")
    )
