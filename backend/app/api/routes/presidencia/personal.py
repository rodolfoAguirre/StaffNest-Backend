from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import case, func, or_, select

from app.api.routes.asistencias.asistencias import ZONA
from app.dependencias import Db, PresidenteActual
from app.models.auditoria import Auditoria
from app.models.estancia import Estancia
from app.models.usuario import EstatusUsuario, Rol, Usuario

router = APIRouter(prefix="/api/v1/presidencia", tags=["Presidencia"])

TipoMovimiento = Literal["alta", "baja", "traslado", "reingreso"]
TIPOS_MOVIMIENTO = ("alta", "baja", "traslado", "reingreso")
IdFiltro = Annotated[int | None, Query(ge=1, le=2_147_483_647)]


class PeriodoPersonal(BaseModel):
    desde: date
    hasta: date


class MovimientoPersonal(BaseModel):
    id: int
    tipo: TipoMovimiento
    usuario_id: int
    actor_usuario_id: int | None
    ocurrido_en: datetime
    origen_id: int | None
    destino_id: int | None
    causa: str | None


class PaginaMovimientos(BaseModel):
    desde: date
    hasta: date
    limite: int
    offset: int
    hay_mas: bool
    movimientos: list[MovimientoPersonal]


class ConteoMovimientos(BaseModel):
    altas: int = 0
    bajas: int = 0
    traslados: int = 0
    reingresos: int = 0


class MovimientosEstancia(BaseModel):
    estancia_id: int
    altas: int = 0
    bajas: int = 0
    reingresos: int = 0
    traslados_entrada: int = 0
    traslados_salida: int = 0


class CausaBaja(BaseModel):
    causa: str | None
    total: int


class DistribucionPersonal(BaseModel):
    estancia_id: int | None
    rol: Rol
    tipo_personal_id: int | None
    total: int


class EstadisticasPersonal(BaseModel):
    corte: datetime
    desde: date
    hasta: date
    estancia_id: int | None
    totales: ConteoMovimientos
    movimientos_por_estancia: list[MovimientosEstancia]
    causas_baja: list[CausaBaja]
    distribucion_actual: list[DistribucionPersonal]


def periodo_personal(
    desde: date | None = None, hasta: date | None = None
) -> PeriodoPersonal:
    hasta = hasta or datetime.now(ZONA).date()
    if hasta.year == 9999 and hasta.month == 12 and hasta.day == 31:
        raise HTTPException(422, "Fecha final fuera de límites")

    try:
        desde = desde or hasta - timedelta(days=29)
    except OverflowError as exc:
        raise HTTPException(422, "Fecha inicial fuera de límites") from exc

    if not 1 <= (hasta - desde).days + 1 <= 366:
        raise HTTPException(422, "El rango debe abarcar entre 1 y 366 días")

    return PeriodoPersonal(desde=desde, hasta=hasta)


Periodo = Annotated[PeriodoPersonal, Depends(periodo_personal)]


def consulta_movimientos(periodo: PeriodoPersonal):
    inicio = datetime.combine(periodo.desde, time.min, ZONA).astimezone(UTC)
    fin = datetime.combine(
        periodo.hasta + timedelta(days=1), time.min, ZONA
    ).astimezone(UTC)

    tipo = Auditoria.valores_nuevos["evento"].as_string()
    estancia = Auditoria.valores_nuevos["estancia_id"].as_string()
    origen = case(
        (tipo == "traslado", Auditoria.valores_nuevos["origen_id"].as_string()),
        (tipo == "baja", estancia),
    )
    destino = case(
        (tipo == "traslado", Auditoria.valores_nuevos["destino_id"].as_string()),
        (tipo.in_(("alta", "reingreso")), estancia),
    )
    causa = case(
        (tipo == "baja", Auditoria.valores_nuevos["causa"].as_string()),
    )

    return (
        select(
            Auditoria.id,
            Auditoria.clave_registro["id"].as_string().label("usuario_id"),
            Auditoria.actor_usuario_id,
            Auditoria.ocurrido_en,
            tipo.label("tipo"),
            origen.label("origen_id"),
            destino.label("destino_id"),
            causa.label("causa"),
        )
        .where(
            Auditoria.tabla == "usuario",
            tipo.in_(TIPOS_MOVIMIENTO),
            Auditoria.clave_registro["id"].as_string().is_not(None),
            Auditoria.ocurrido_en >= inicio.replace(tzinfo=None),
            Auditoria.ocurrido_en < fin.replace(tzinfo=None),
        )
        .subquery()
    )


@router.get("/movimientos-personal")
def listar_movimientos_personal(
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    periodo: Periodo,
    tipo: TipoMovimiento | None = None,
    usuario_id: IdFiltro = None,
    origen_id: IdFiltro = None,
    destino_id: IdFiltro = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginaMovimientos:
    eventos = consulta_movimientos(periodo).c
    consulta = select(eventos)

    if tipo is not None:
        consulta = consulta.where(eventos.tipo == tipo)
    for columna, valor in (
        (eventos.usuario_id, usuario_id),
        (eventos.origen_id, origen_id),
        (eventos.destino_id, destino_id),
    ):
        if valor is not None:
            consulta = consulta.where(columna == str(valor))

    filas = db.execute(
        consulta.order_by(eventos.ocurrido_en.desc(), eventos.id.desc())
        .offset(offset)
        .limit(limite + 1)
    ).mappings().all()

    response.headers["Cache-Control"] = "no-store"
    return PaginaMovimientos(
        **periodo.model_dump(),
        limite=limite,
        offset=offset,
        hay_mas=len(filas) > limite,
        movimientos=[
            MovimientoPersonal.model_validate({
                **fila,
                "ocurrido_en": fila["ocurrido_en"].replace(tzinfo=UTC),
            })
            for fila in filas[:limite]
        ],
    )


@router.get("/estadisticas/personal")
def obtener_estadisticas_personal(
    db: Db,
    presidente: PresidenteActual,
    response: Response,
    periodo: Periodo,
    estancia_id: IdFiltro = None,
) -> EstadisticasPersonal:
    corte = datetime.now(UTC)
    if estancia_id is not None and db.get(Estancia, estancia_id) is None:
        raise HTTPException(404, "Estancia no encontrada")

    eventos = consulta_movimientos(periodo).c
    dimensiones = (eventos.tipo, eventos.origen_id, eventos.destino_id, eventos.causa)
    consulta = select(*dimensiones, func.count()).group_by(*dimensiones)
    if estancia_id is not None:
        consulta = consulta.where(or_(
            eventos.origen_id == str(estancia_id),
            eventos.destino_id == str(estancia_id),
        ))

    totales = Counter()
    causas = Counter()
    por_estancia: dict[int, MovimientosEstancia] = {}

    for tipo, origen, destino, causa, total in db.execute(consulta):
        totales[tipo] += total
        if tipo == "baja":
            causas[causa] += total

        if tipo == "traslado":
            efectos = ((origen, "traslados_salida"), (destino, "traslados_entrada"))
        elif tipo == "baja":
            efectos = ((origen, "bajas"),)
        elif tipo == "alta":
            efectos = ((destino, "altas"),)
        else:
            efectos = ((destino, "reingresos"),)

        for id_registrado, campo in efectos:
            if id_registrado is None:
                continue
            id_estancia = int(id_registrado)
            if estancia_id is not None and id_estancia != estancia_id:
                continue
            if id_estancia not in por_estancia:
                por_estancia[id_estancia] = MovimientosEstancia(estancia_id=id_estancia)
            grupo = por_estancia[id_estancia]
            setattr(grupo, campo, getattr(grupo, campo) + total)

    dimensiones_actuales = (Usuario.estancia_id, Usuario.rol, Usuario.tipo_personal_id)
    consulta_actual = (
        select(*dimensiones_actuales, func.count())
        .where(
            Usuario.rol.in_((Rol.empleado, Rol.asistente, Rol.responsable)),
            Usuario.estatus.in_((
                EstatusUsuario.activo,
                EstatusUsuario.en_permiso,
                EstatusUsuario.en_vacaciones,
            )),
        )
        .group_by(*dimensiones_actuales)
        .order_by(*dimensiones_actuales)
    )
    if estancia_id is not None:
        consulta_actual = consulta_actual.where(Usuario.estancia_id == estancia_id)

    response.headers["Cache-Control"] = "no-store"
    return EstadisticasPersonal(
        **periodo.model_dump(),
        corte=corte,
        estancia_id=estancia_id,
        totales=ConteoMovimientos(
            altas=totales["alta"],
            bajas=totales["baja"],
            traslados=totales["traslado"],
            reingresos=totales["reingreso"],
        ),
        movimientos_por_estancia=[por_estancia[id_] for id_ in sorted(por_estancia)],
        causas_baja=[
            CausaBaja(causa=causa, total=causas[causa])
            for causa in sorted(causas, key=lambda valor: (valor is None, valor or ""))
        ],
        distribucion_actual=[
            DistribucionPersonal(
                estancia_id=estancia,
                rol=rol,
                tipo_personal_id=tipo_personal,
                total=total,
            )
            for estancia, rol, tipo_personal, total in db.execute(consulta_actual)
        ],
    )