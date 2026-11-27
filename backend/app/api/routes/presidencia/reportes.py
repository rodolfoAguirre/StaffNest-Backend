import csv
from datetime import UTC, date, datetime, time, timedelta
from io import StringIO
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel
from sqlalchemy import or_, select

from app.api.routes.asistencias.asistencias import ZONA
from app.api.routes.presidencia.personal import (
    IdFiltro,
    MovimientoPersonal,
    Periodo,
    TipoMovimiento,
    consulta_movimientos,
)
from app.dependencias import Db, PresidenteActual
from app.models.asistencia import Asistencia
from app.models.ausencia import Ausencia
from app.models.incidente import Incidente
from app.models.solicitud import Solicitud
from app.models.usuario import Usuario

router = APIRouter(prefix="/api/v1", tags=["Presidencia"])

MAX_FILAS_REPORTE = 5_000
COLUMNAS_REPORTE = (
    "id",
    "tipo",
    "usuario_id",
    "actor_usuario_id",
    "ocurrido_en",
    "origen_id",
    "destino_id",
    "causa",
)

TipoHistorial = Literal[
    "asistencias", "solicitudes", "ausencias", "incidentes", "movimientos"
]


class FiltrosReporte(BaseModel):
    desde: date
    hasta: date
    tipo: TipoMovimiento | None
    usuario_id: int | None
    origen_id: int | None
    destino_id: int | None


class ReportePersonal(BaseModel):
    filtros: FiltrosReporte
    total: int
    filas: list[MovimientoPersonal]


class ReferenciaHistorial(BaseModel):
    id: int | UUID
    fecha: datetime | date
    fecha_fin: date | None = None
    tipo_movimiento: TipoMovimiento | None = None


class SeccionHistorial(BaseModel):
    hay_mas: bool
    registros: list[ReferenciaHistorial]


class HistorialUsuario(BaseModel):
    usuario_id: int
    desde: date
    hasta: date
    limite: int
    offset: int
    secciones: dict[TipoHistorial, SeccionHistorial]


def filtros_reporte(
    periodo: Periodo,
    tipo: TipoMovimiento | None = None,
    usuario_id: IdFiltro = None,
    origen_id: IdFiltro = None,
    destino_id: IdFiltro = None,
) -> FiltrosReporte:
    return FiltrosReporte(
        **periodo.model_dump(),
        tipo=tipo,
        usuario_id=usuario_id,
        origen_id=origen_id,
        destino_id=destino_id,
    )


Filtros = Annotated[FiltrosReporte, Depends(filtros_reporte)]


def obtener_filas_reporte(db: Db, periodo: Periodo, filtros: Filtros) -> ReportePersonal:
    eventos = consulta_movimientos(periodo).c
    consulta = select(eventos)

    if filtros.tipo is not None:
        consulta = consulta.where(eventos.tipo == filtros.tipo)

    for campo in ("usuario_id", "origen_id", "destino_id"):
        valor = getattr(filtros, campo)
        if valor is not None:
            consulta = consulta.where(eventos[campo] == str(valor))

    filas = db.execute(
        consulta.order_by(eventos.ocurrido_en.desc(), eventos.id.desc())
        .limit(MAX_FILAS_REPORTE + 1)
    ).mappings().all()

    if len(filas) > MAX_FILAS_REPORTE:
        raise HTTPException(422, "El reporte supera 5000 filas. Acota los filtros.")

    return ReportePersonal(
        filtros=filtros,
        total=len(filas),
        filas=[
            MovimientoPersonal.model_validate({
                **fila,
                "ocurrido_en": fila["ocurrido_en"].replace(tzinfo=UTC),
            })
            for fila in filas
        ],
    )


def celda_csv(valor: object) -> object:
    # Evita que una causa de baja escrita por un usuario se abra como fórmula.
    if isinstance(valor, str) and (
        valor.startswith(("\t", "\r", "\n"))
        or valor.lstrip().startswith(("=", "+", "-", "@"))
    ):
        return "'" + valor
    return valor


def consultas_historial(periodo: Periodo, usuario_id: int):
    inicio = datetime.combine(periodo.desde, time.min, ZONA)
    fin = datetime.combine(periodo.hasta + timedelta(days=1), time.min, ZONA)
    inicio_utc = inicio.astimezone(UTC).replace(tzinfo=None)
    fin_utc = fin.astimezone(UTC).replace(tzinfo=None)
    eventos = consulta_movimientos(periodo).c

    return {
        "asistencias": select(
            Asistencia.id, Asistencia.inicio_programado.label("fecha"),
        ).where(
            Asistencia.usuario_id == usuario_id,
            Asistencia.inicio_programado >= inicio_utc,
            Asistencia.inicio_programado < fin_utc,
        ),
        "solicitudes": select(
            Solicitud.id, Solicitud.creada_en.label("fecha"),
        ).where(
            Solicitud.usuario_id == usuario_id,
            Solicitud.creada_en >= inicio_utc,
            Solicitud.creada_en < fin_utc,
        ),
        "ausencias": select(
            Ausencia.id,
            Ausencia.fecha_inicio.label("fecha"),
            Ausencia.fecha_fin,
        ).where(
            Ausencia.usuario_id == usuario_id,
            Ausencia.fecha_inicio <= periodo.hasta,
            Ausencia.fecha_fin >= periodo.desde,
        ),
        "incidentes": select(
            Incidente.id, Incidente.creado_en.label("fecha"),
        ).where(
            or_(
                Incidente.usuario_reportado_id == usuario_id,
                Incidente.reportado_por_id == usuario_id,
            ),
            Incidente.creado_en >= inicio_utc,
            Incidente.creado_en < fin_utc,
        ),
        "movimientos": select(
            eventos.id,
            eventos.ocurrido_en.label("fecha"),
            eventos.tipo.label("tipo_movimiento"),
        ).where(eventos.usuario_id == str(usuario_id)),
    }


@router.get("/presidencia/reportes/personal")
def consultar_reporte_personal(
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    periodo: Periodo,
    filtros: Filtros,
) -> ReportePersonal:
    reporte = obtener_filas_reporte(db, periodo, filtros)
    response.headers["Cache-Control"] = "no-store"
    return reporte


@router.get("/presidencia/reportes/personal.csv", response_class=Response)
def exportar_reporte_personal(
    db: Db,
    presidente: PresidenteActual,
    periodo: Periodo,
    filtros: Filtros,
) -> Response:
    reporte = obtener_filas_reporte(db, periodo, filtros)
    salida = StringIO(newline="")
    escritor = csv.writer(salida)
    escritor.writerow(COLUMNAS_REPORTE)

    for fila in reporte.filas:
        datos = fila.model_dump(mode="json")
        escritor.writerow([celda_csv(datos[columna]) for columna in COLUMNAS_REPORTE])

    return Response(
        content=salida.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="reporte-personal.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/usuarios/{usuario_id}/historial")
def obtener_historial_usuario(
    usuario_id: Annotated[int, Path(ge=1, le=2_147_483_647)],
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    periodo: Periodo,
    tipo: TipoHistorial | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> HistorialUsuario:
    if db.scalar(select(Usuario.id).where(Usuario.id == usuario_id)) is None:
        raise HTTPException(404, "Usuario no encontrado")

    secciones = {}
    for nombre, consulta in consultas_historial(periodo, usuario_id).items():
        if tipo is not None and nombre != tipo:
            continue

        columnas = consulta.selected_columns
        filas = db.execute(
            consulta.order_by(columnas.fecha.desc(), columnas.id.desc())
            .offset(offset)
            .limit(limite + 1)
        ).mappings().all()

        registros = []
        for fila in filas[:limite]:
            fecha = fila["fecha"]
            if isinstance(fecha, datetime):
                fecha = fecha.replace(tzinfo=UTC)
            registros.append(ReferenciaHistorial.model_validate({**fila, "fecha": fecha}))

        secciones[nombre] = SeccionHistorial(
            hay_mas=len(filas) > limite,
            registros=registros,
        )

    response.headers["Cache-Control"] = "no-store"
    return HistorialUsuario(
        usuario_id=usuario_id,
        **periodo.model_dump(),
        limite=limite,
        offset=offset,
        secciones=secciones,
    )