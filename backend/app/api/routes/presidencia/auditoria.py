from datetime import UTC, datetime, time, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Response
from pydantic import BaseModel
from sqlalchemy import select

from app.api.routes.asistencias.asistencias import ZONA
from app.api.routes.presidencia.personal import IdFiltro, Periodo
from app.dependencias import Db, PresidenteActual
from app.models.auditoria import Auditoria, OperacionAuditoria

router = APIRouter(prefix="/api/v1/auditoria", tags=["Auditoría"])

CAMPOS_CLAVE = (
    "id",
    "usuario_id",
    "permiso_id",
    "task_set_template_id",
    "task_template_id",
)

CAMPOS_ENTEROS = (
    "asistencia_id",
    "creado_por_id",
    "daily_task_set_id",
    "destino_id",
    "estancia_id",
    "min_personal_requerido",
    "orden",
    "origen_id",
    "permiso_id",
    "reportado_por_id",
    "resuelto_por_id",
    "sala_id",
    "task_set_template_id",
    "task_template_id",
    "tipo_incidente_id",
    "tipo_personal_id",
    "tipo_solicitud_id",
    "tolerancia_fin",
    "tolerancia_inicio",
    "turno_template_id",
    "usuario_id",
    "usuario_reportado_id",
)

CAMPOS_BOOLEANOS = ("activo", "completado")

CAMPOS_FECHA = (
    "creada_en",
    "creado_en",
    "entrada",
    "expira_en",
    "fecha",
    "fecha_fin",
    "fecha_inicio",
    "fin_programado",
    "inicio_programado",
    "resuelta_en",
    "resuelto_en",
    "revocada_en",
    "salida",
)

VALORES_PERMITIDOS = {
    "evento": {"alta", "baja", "traslado", "reingreso"},
    "rol": {"presidente", "responsable", "asistente", "empleado"},
    "tipo": {"permiso", "vacaciones", "general", "especifico"},
    "estatus_entrada": {"a_tiempo", "entrada_temprana", "entrada_tardia", "ausente"},
    "estatus": {
        "activo", "baja", "transferido", "en_permiso", "en_vacaciones",
        "pendiente", "aprobada", "rechazada",
        "abierto", "en_revision", "resuelto", "descartado",
    },
}

ValorAuditado = int | bool | str | None


class EventoAuditoria(BaseModel):
    id: int
    actor_usuario_id: int | None
    actor_identificador: str
    operacion: OperacionAuditoria
    tabla: str
    clave_registro: dict[str, int | str]
    ocurrido_en: datetime
    request_id: str | None


class DetalleAuditoria(EventoAuditoria):
    valores_anteriores: dict[str, ValorAuditado] | None
    valores_nuevos: dict[str, ValorAuditado] | None


class PaginaAuditoria(BaseModel):
    desde: str
    hasta: str
    limite: int
    offset: int
    hay_mas: bool
    eventos: list[EventoAuditoria]


COLUMNAS_EVENTO = (
    Auditoria.id,
    Auditoria.actor_usuario_id,
    Auditoria.actor_identificador,
    Auditoria.operacion,
    Auditoria.tabla,
    Auditoria.clave_registro,
    Auditoria.ocurrido_en,
    Auditoria.request_id,
)


def proyectar_clave(datos: object) -> dict[str, int | str]:
    if not isinstance(datos, dict):
        return {}

    clave: dict[str, int | str] = {}
    for campo in CAMPOS_CLAVE:
        valor = datos.get(campo)
        if type(valor) is int and valor > 0:
            clave[campo] = valor
        elif campo == "id" and isinstance(valor, str) and len(valor) == 36:
            try:
                clave[campo] = str(UUID(valor))
            except ValueError:
                continue
    return clave


def proyectar_snapshot(datos: object) -> dict[str, ValorAuditado] | None:
    if datos is None:
        return None
    if not isinstance(datos, dict):
        return {}

    resultado: dict[str, ValorAuditado] = {}
    for campo in CAMPOS_ENTEROS:
        if campo in datos and (datos[campo] is None or type(datos[campo]) is int):
            resultado[campo] = datos[campo]

    for campo in CAMPOS_BOOLEANOS:
        if type(datos.get(campo)) is bool:
            resultado[campo] = datos[campo]

    for campo, admitidos in VALORES_PERMITIDOS.items():
        valor = datos.get(campo)
        if isinstance(valor, str) and valor in admitidos:
            resultado[campo] = valor
        elif campo in datos and valor is None:
            resultado[campo] = None

    for campo in CAMPOS_FECHA:
        valor = datos.get(campo)
        if campo in datos and valor is None:
            resultado[campo] = None
        elif isinstance(valor, str) and 10 <= len(valor) <= 40:
            try:
                fecha = datetime.fromisoformat(valor)
            except ValueError:
                continue
            resultado[campo] = fecha.date().isoformat() if len(valor) == 10 else fecha.isoformat()

    return resultado


def proyectar_evento(fila) -> EventoAuditoria:
    return EventoAuditoria(
        id=fila.id,
        actor_usuario_id=fila.actor_usuario_id,
        actor_identificador=fila.actor_identificador,
        operacion=fila.operacion,
        tabla=fila.tabla,
        clave_registro=proyectar_clave(fila.clave_registro),
        ocurrido_en=fila.ocurrido_en.replace(tzinfo=UTC),
        request_id=fila.request_id,
    )


@router.get("")
def listar_auditoria(
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    periodo: Periodo,
    actor_usuario_id: IdFiltro = None,
    tabla: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    operacion: OperacionAuditoria | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> PaginaAuditoria:
    inicio = datetime.combine(periodo.desde, time.min, ZONA).astimezone(UTC)
    fin = datetime.combine(
        periodo.hasta + timedelta(days=1), time.min, ZONA
    ).astimezone(UTC)

    consulta = select(*COLUMNAS_EVENTO).where(
        Auditoria.ocurrido_en >= inicio.replace(tzinfo=None),
        Auditoria.ocurrido_en < fin.replace(tzinfo=None),
    )
    if actor_usuario_id is not None:
        consulta = consulta.where(Auditoria.actor_usuario_id == actor_usuario_id)
    if tabla is not None:
        consulta = consulta.where(Auditoria.tabla == tabla)
    if operacion is not None:
        consulta = consulta.where(Auditoria.operacion == operacion)

    filas = db.execute(
        consulta.order_by(Auditoria.ocurrido_en.desc(), Auditoria.id.desc())
        .offset(offset)
        .limit(limite + 1)
    ).all()

    response.headers["Cache-Control"] = "no-store"
    return PaginaAuditoria(
        desde=periodo.desde.isoformat(),
        hasta=periodo.hasta.isoformat(),
        limite=limite,
        offset=offset,
        hay_mas=len(filas) > limite,
        eventos=[proyectar_evento(fila) for fila in filas[:limite]],
    )


@router.get("/{auditoria_id}")
def obtener_detalle_auditoria(
    auditoria_id: Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)],
    db: Db,
    presidente: PresidenteActual,
    response: Response,
) -> DetalleAuditoria:
    fila = db.execute(
        select(
            *COLUMNAS_EVENTO,
            Auditoria.valores_anteriores,
            Auditoria.valores_nuevos,
        ).where(Auditoria.id == auditoria_id)
    ).one_or_none()

    if fila is None:
        raise HTTPException(404, "Evento de auditoría no encontrado")

    response.headers["Cache-Control"] = "no-store"
    return DetalleAuditoria(
        **proyectar_evento(fila).model_dump(),
        valores_anteriores=proyectar_snapshot(fila.valores_anteriores),
        valores_nuevos=proyectar_snapshot(fila.valores_nuevos),
    )