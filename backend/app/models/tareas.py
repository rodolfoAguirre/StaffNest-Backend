"""CONTIENE TODAS LAS TABLAS RELACIONADAS CON TASK (5 TABLAS)"""

from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TipoTaskSetTemplate(StrEnum):
    general = "general"
    especifico = "especifico"


class TaskTemplate(Base):
    __tablename__ = "task_template"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), unique=True)
    descripcion: Mapped[str | None] = mapped_column(Text)
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))


class TaskSetTemplate(Base):
    __tablename__ = "task_set_template"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150))
    descripcion: Mapped[str | None] = mapped_column(Text)
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
    tipo: Mapped[TipoTaskSetTemplate] = mapped_column(
        Enum(TipoTaskSetTemplate, name="tipo_task_set_template")
    )


class TaskSetTemplateTaskTemplate(Base):
    __tablename__ = "task_set_template_task_template"
    __table_args__ = (
        CheckConstraint(
            "orden >= 1",
            name="task_set_template_orden_positivo",
        ),
    )

    task_set_template_id: Mapped[int] = mapped_column(
        ForeignKey("task_set_template.id"), primary_key=True
    )
    task_template_id: Mapped[int] = mapped_column(
        ForeignKey("task_template.id"), primary_key=True
    )
    orden: Mapped[int]


class DailyTaskSet(Base):
    __tablename__ = "daily_task_set"
    __table_args__ = (
        Index("ix_daily_task_set_estancia_fecha", "estancia_id", "fecha", unique=True),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    estancia_id: Mapped[int] = mapped_column(ForeignKey("estancia.id"))
    task_set_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("task_set_template.id")
    )
    fecha: Mapped[date]
    titulo: Mapped[str | None] = mapped_column(String(150))
    texto: Mapped[str | None] = mapped_column(Text)


class Task(Base):
    __tablename__ = "task"
    __table_args__ = (
        CheckConstraint(
            "(asistencia_id IS NOT NULL AND daily_task_set_id IS NULL) OR "
            "(asistencia_id IS NULL AND daily_task_set_id IS NOT NULL)",
            name="task_un_solo_padre",
        ),
        CheckConstraint(
            "orden >= 1",
            name="task_orden_positivo",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    asistencia_id: Mapped[int | None] = mapped_column(
        ForeignKey("asistencia.id"), index=True
    )
    daily_task_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("daily_task_set.id"), index=True
    )
    task_template_id: Mapped[int | None] = mapped_column(ForeignKey("task_template.id"))
    sala_id: Mapped[int | None] = mapped_column(ForeignKey("sala.id"))
    nombre: Mapped[str] = mapped_column(String(150))
    descripcion: Mapped[str | None] = mapped_column(Text)
    orden: Mapped[int]
    completado: Mapped[bool] = mapped_column(server_default=false())
