from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import Date, String, cast, func, literal, select

from app.api.routes.asistencias.asistencias import ZONA
from app.dependencias import Db, PresidenteActual
from app.models.asistencia import Asistencia, EstatusEntrada
from app.models.ausencia import Ausencia
from app.models.estancia import Estancia
from app.models.solicitud import EstatusSolicitud, Solicitud, TipoSolicitud

router = APIRouter(prefix="/api/v1/presidencia", tags=["Presidencia"])

Agrupacion = Literal["dia", "estancia"]
IdFiltro = Annotated[int | None, Query(ge=1, le=2_147_483_647)]


class MetricasAsistencia(BaseModel):
    concluidos: int = 0
    evaluables: int = 0
    asistidos: int = 0
    ausentes: int = 0
    excluidos_por_ausencia: int = 0
    sin_entrada_sin_clasificar: int = 0
    sin_salida: int = 0
    retrasos_brutos: int = 0
    retrasos_justificados: int = 0
    retrasos_sin_justificar: int = 0
    salidas_anticipadas: int = 0
    autorizaciones_salida_anticipada: int = 0
    tasa_asistencia: float | None = None
    tasa_ausentismo: float | None = None


class GrupoAsistencia(MetricasAsistencia):
    fecha: date | None = None
    estancia_id: int | None = None


class EstadisticasAsistencia(BaseModel):
    corte: datetime
    zona_horaria: str
    desde: date
    hasta: date
    estancia_id: int | None
    agrupacion: Agrupacion
    totales: MetricasAsistencia
    grupos: list[GrupoAsistencia]


def solicitud_aprobada(tipo: str, modalidad: str | None = None):
    consulta = (
        select(Solicitud.id)
        .join(TipoSolicitud, TipoSolicitud.id == Solicitud.tipo_solicitud_id)
        .where(
            Solicitud.usuario_id == Asistencia.usuario_id,
            Solicitud.estatus == EstatusSolicitud.aprobada,
            TipoSolicitud.nombre == tipo,
            Solicitud.detalles["asistencia_id"].as_string()
            == cast(Asistencia.id, String),
        )
    )
    if modalidad is not None:
        consulta = consulta.where(
            Solicitud.detalles["modalidad"].as_string() == modalidad
        )
    return consulta.exists()


def fecha_local_sql(instante):
    # Las columnas de asistencia almacenan UTC sin zona.
    return cast(func.timezone(ZONA.key, func.timezone("UTC", instante)), Date)


def acumular(metricas: MetricasAsistencia, fila) -> None:
    metricas.concluidos += 1

    if fila.ausencia_autorizada:
        metricas.excluidos_por_ausencia += 1
        return

    if fila.entrada is None:
        if fila.estatus_entrada == EstatusEntrada.ausente:
            metricas.evaluables += 1
            metricas.ausentes += 1
        else:
            metricas.sin_entrada_sin_clasificar += 1
    else:
        metricas.evaluables += 1
        metricas.asistidos += 1

        retraso = fila.entrada - fila.inicio_programado
        if retraso > timedelta(minutes=fila.tolerancia_inicio):
            metricas.retrasos_brutos += 1
            if fila.retraso_justificado:
                metricas.retrasos_justificados += 1
            else:
                metricas.retrasos_sin_justificar += 1

        if fila.salida is None:
            metricas.sin_salida += 1
        elif fila.fin_programado - fila.salida > timedelta(minutes=fila.tolerancia_fin):
            metricas.salidas_anticipadas += 1

    if fila.salida_autorizada:
        metricas.autorizaciones_salida_anticipada += 1


def calcular_tasas(metricas: MetricasAsistencia) -> None:
    if metricas.evaluables:
        metricas.tasa_asistencia = 100 * metricas.asistidos / metricas.evaluables
        metricas.tasa_ausentismo = 100 * metricas.ausentes / metricas.evaluables


@router.get("/estadisticas/asistencia")
def obtener_estadisticas_asistencia(
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    desde: date | None = None,
    hasta: date | None = None,
    estancia_id: IdFiltro = None,
    agrupacion: Agrupacion = "dia",
) -> EstadisticasAsistencia:
    corte = datetime.now(UTC)
    hasta = hasta or corte.astimezone(ZONA).date()

    try:
        desde = desde or hasta - timedelta(days=29)
        dias = (hasta - desde).days + 1
        if not 1 <= dias <= 366:
            raise HTTPException(422, "El rango debe abarcar entre 1 y 366 días")

        inicio_utc = datetime.combine(desde, time.min, ZONA).astimezone(UTC)
        fin_utc = datetime.combine(
            hasta + timedelta(days=1), time.min, ZONA
        ).astimezone(UTC)
    except OverflowError as exc:
        raise HTTPException(422, "Rango de fechas fuera de límites") from exc

    if estancia_id is not None and db.get(Estancia, estancia_id) is None:
        raise HTTPException(404, "Estancia no encontrada")

    fecha_inicio = fecha_local_sql(Asistencia.inicio_programado)
    # Un turno que termina a medianoche no ocupa el día siguiente.
    fecha_fin = fecha_local_sql(
        Asistencia.fin_programado - literal(timedelta(microseconds=1))
    )
    ausencia_autorizada = (
        select(Ausencia.id)
        .where(
            Ausencia.usuario_id == Asistencia.usuario_id,
            Ausencia.fecha_inicio <= fecha_fin,
            Ausencia.fecha_fin >= fecha_inicio,
        )
        .exists()
    )

    consulta = select(
        Asistencia.estancia_id,
        Asistencia.inicio_programado,
        Asistencia.fin_programado,
        Asistencia.entrada,
        Asistencia.salida,
        Asistencia.estatus_entrada,
        Asistencia.tolerancia_inicio,
        Asistencia.tolerancia_fin,
        fecha_inicio.label("fecha"),
        ausencia_autorizada.label("ausencia_autorizada"),
        solicitud_aprobada(
            "aclaracion_retraso", modalidad="justificacion"
        ).label("retraso_justificado"),
        solicitud_aprobada("salida_anticipada").label("salida_autorizada"),
    ).where(
        Asistencia.inicio_programado >= inicio_utc.replace(tzinfo=None),
        Asistencia.inicio_programado < fin_utc.replace(tzinfo=None),
        Asistencia.fin_programado <= corte.replace(tzinfo=None),
    )
    if estancia_id is not None:
        consulta = consulta.where(Asistencia.estancia_id == estancia_id)

    totales = MetricasAsistencia()
    grupos: dict[date | int, GrupoAsistencia] = {}

    with db.execute(consulta.execution_options(yield_per=1000)) as filas:
        for fila in filas:
            clave = fila.fecha if agrupacion == "dia" else fila.estancia_id
            if clave not in grupos:
                grupos[clave] = GrupoAsistencia(
                    fecha=fila.fecha if agrupacion == "dia" else None,
                    estancia_id=fila.estancia_id if agrupacion == "estancia" else None,
                )
            acumular(totales, fila)
            acumular(grupos[clave], fila)

    calcular_tasas(totales)
    resultados = [grupos[clave] for clave in sorted(grupos)]
    for grupo in resultados:
        calcular_tasas(grupo)

    response.headers["Cache-Control"] = "no-store"
    return EstadisticasAsistencia(
        corte=corte,
        zona_horaria=ZONA.key,
        desde=desde,
        hasta=hasta,
        estancia_id=estancia_id,
        agrupacion=agrupacion,
        totales=totales,
        grupos=resultados,
    )