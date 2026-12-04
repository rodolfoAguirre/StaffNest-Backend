import hmac
import math
import os
from collections import deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.routes.acceso.usuarios import actor_para_escritura
from app.dependencias import Db, UsuarioActual
from app.models.asistencia import Asistencia, EstatusEntrada
from app.models.auditoria import OperacionAuditoria
from app.models.ausencia import Ausencia
from app.models.estancia import Estancia
from app.models.permiso import Permiso
from app.models.usuario import Rol, Usuario
from app.models.usuario_permiso import UsuarioPermiso

from .asistencias import AsistenciaLectura, ZONA, datos_auditoria_asistencia
from .turno_template import auditar


VIGENCIA_SEGUNDOS = 180
RADIO_METROS = 200
MAX_FALLOS_USUARIO = 5
MAX_FALLOS_IP = 30
VENTANA_FALLOS_SEGUNDOS = 300

# Cada entrada contiene el instante del fallo, el ID del usuario y la IP (en memoria)
_fallos: deque[tuple[float, int, str]] = deque()
_lock_fallos = Lock()


class RutaMarca(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def procesar(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                # Evita incluir el código o las coordenadas en el detalle del 422.
                raise HTTPException(422, "Datos de asistencia inválidos") from None

        return procesar


router = APIRouter(
    prefix="/api/v1",
    tags=["Registro de asistencia"],
    route_class=RutaMarca,
)


class Coordenadas(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    latitud: Annotated[float, Field(ge=-90, le=90)]
    longitud: Annotated[float, Field(ge=-180, le=180)]


class MarcaEnLinea(Coordenadas):
    codigo: Annotated[
        str, Field(strict=True, min_length=5, max_length=5, pattern=r"^[0-9]{5}$")
    ]


class MarcaSinConexion(Coordenadas):
    ocurrido_en: AwareDatetime


DatosMarca = MarcaEnLinea | MarcaSinConexion


class CodigoVigente(BaseModel):
    codigo: str
    valido_desde: datetime
    valido_hasta: datetime


def cargar_clave() -> bytes:
    try:
        clave = bytes.fromhex(os.environ["ASISTENCIA_CODE_SECRET"])
    except (KeyError, ValueError):
        raise RuntimeError(
            "Configura ASISTENCIA_CODE_SECRET como una clave hexadecimal"
        ) from None

    if len(clave) < 32:
        raise RuntimeError("ASISTENCIA_CODE_SECRET requiere al menos 32 bytes")

    return clave


CLAVE_CODIGOS = cargar_clave()


def codigo_vigente(estancia_id: int, ahora: datetime) -> CodigoVigente:
    intervalo = int(ahora.timestamp()) // VIGENCIA_SEGUNDOS
    mensaje = f"staffnest:asistencia:{estancia_id}:{intervalo}".encode("ascii")
    digest = hmac.digest(CLAVE_CODIGOS, mensaje, "sha256")
    numero = int.from_bytes(digest[:8], "big") % 100_000

    desde = datetime.fromtimestamp(intervalo * VIGENCIA_SEGUNDOS, UTC)
    return CodigoVigente(
        codigo=f"{numero:05d}",
        valido_desde=desde,
        valido_hasta=desde + timedelta(seconds=VIGENCIA_SEGUNDOS),
    )


def puede_ver_codigo(db: Db, actor: Usuario) -> bool:
    if actor.rol == Rol.responsable:
        return True
    if actor.rol != Rol.asistente:
        return False

    permiso = db.scalar(
        select(UsuarioPermiso.permiso_id)
        .join(Permiso, Permiso.id == UsuarioPermiso.permiso_id)
        .where(
            UsuarioPermiso.usuario_id == actor.id,
            Permiso.clave == "codigo_asistencia.ver",
        )
    )
    return permiso is not None


def distancia_metros(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = lat2_rad - lat1_rad
    delta_lon = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(min(1.0, a)))


def verificar_codigo_y_ubicacion(usuario_id: int, ip: str, valido: bool) -> None:
    with _lock_fallos:
        ahora = monotonic()
        vencimiento = ahora - VENTANA_FALLOS_SEGUNDOS

        while _fallos and _fallos[0][0] <= vencimiento:
            _fallos.popleft()

        fallos_usuario = sum(uid == usuario_id for _, uid, _ in _fallos)
        fallos_ip = sum(origen == ip for _, _, origen in _fallos)

        if fallos_usuario >= MAX_FALLOS_USUARIO or fallos_ip >= MAX_FALLOS_IP:
            raise HTTPException(
                429,
                "Demasiados intentos de registro",
                headers={"Retry-After": str(VENTANA_FALLOS_SEGUNDOS)},
            )

        if not valido:
            _fallos.append((ahora, usuario_id, ip))
            raise HTTPException(403, "No se pudo validar el código o la ubicación")


def registrar_marca(
    tipo: Literal["entrada", "salida"],
    asistencia_id: int,
    datos: DatosMarca,
    usuario: Usuario,
    db: Db,
    request: Request,
) -> AsistenciaLectura:
    actor = actor_para_escritura(db, usuario.id)
    if actor.rol != Rol.empleado:
        raise HTTPException(403, "Se requiere el rol de empleado")

    asistencia = db.scalar(
        select(Asistencia)
        .where(
            Asistencia.id == asistencia_id,
            Asistencia.usuario_id == actor.id,
            Asistencia.estancia_id == actor.estancia_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if asistencia is None:
        raise HTTPException(404, "Asistencia no encontrada")

    # Si Android reenvía la petición porque perdió la respuesta,
    # devuelve la marca original después de comprobar a quién pertenece.
    if getattr(asistencia, tipo) is not None:
        return AsistenciaLectura.model_validate(asistencia)

    estancia = db.get(Estancia, asistencia.estancia_id)
    if estancia is None:
        raise HTTPException(404, "Estancia no encontrada")

    ahora = datetime.now(UTC)
    instante = datos.ocurrido_en.astimezone(UTC) if isinstance(datos, MarcaSinConexion) else ahora
    if instante > ahora:
        raise HTTPException(422, "La marca no puede estar en el futuro")
    marca = instante.replace(tzinfo=None)

    if tipo == "entrada":
        abre = asistencia.inicio_programado - timedelta(minutes=30)
        if not abre <= marca <= asistencia.fin_programado:
            raise HTTPException(409, "Fuera de la ventana de entrada")

    else:
        if asistencia.entrada is None:
            raise HTTPException(409, "Primero registra la entrada")

        cierra = asistencia.fin_programado + timedelta(hours=2)
        if not asistencia.entrada <= marca <= cierra:
            raise HTTPException(409, "Fuera de la ventana de salida")

    if tipo == "entrada" or isinstance(datos, MarcaSinConexion):
        fecha_local = instante.astimezone(ZONA).date()
        ausencia = db.scalar(
            select(Ausencia.id)
            .where(
                Ausencia.usuario_id == actor.id,
                Ausencia.fecha_inicio <= fecha_local,
                Ausencia.fecha_fin >= fecha_local,
            )
            .limit(1)
        )
        if ausencia is not None:
            raise HTTPException(409, "El empleado tiene una ausencia autorizada")

    distancia = distancia_metros(
        datos.latitud,
        datos.longitud,
        estancia.latitud,
        estancia.longitud,
    )
    valido = distancia <= RADIO_METROS
    if isinstance(datos, MarcaEnLinea):
        esperado = codigo_vigente(estancia.id, ahora).codigo
        valido = hmac.compare_digest(datos.codigo, esperado) and valido
    ip = request.client.host if request.client else "desconocida"
    verificar_codigo_y_ubicacion(actor.id, ip, valido)

    anteriores = datos_auditoria_asistencia(asistencia)

    if tipo == "entrada":
        asistencia.entrada = marca
        diferencia = marca - asistencia.inicio_programado

        if diferencia < timedelta(0):
            asistencia.estatus_entrada = EstatusEntrada.entrada_temprana
        elif diferencia <= timedelta(minutes=asistencia.tolerancia_inicio):
            asistencia.estatus_entrada = EstatusEntrada.a_tiempo
        else:
            asistencia.estatus_entrada = EstatusEntrada.entrada_tardia
    else:
        asistencia.salida = marca

    auditar(
        db,
        actor,
        str(uuid4()),
        OperacionAuditoria.update,
        Asistencia.__tablename__,
        asistencia.id,
        anteriores,
        datos_auditoria_asistencia(asistencia),
    )

    resultado = AsistenciaLectura.model_validate(asistencia)
    db.commit()
    return resultado


@router.get("/estancias/{estancia_id}/codigo-asistencia")
def obtener_codigo(
    estancia_id: int,
    usuario: UsuarioActual,
    db: Db,
    response: Response,
) -> CodigoVigente:
    if not puede_ver_codigo(db, usuario):
        raise HTTPException(403, "Sin permiso para consultar el código")
    if usuario.estancia_id != estancia_id:
        raise HTTPException(404, "Estancia no encontrada")

    response.headers["Cache-Control"] = "no-store"
    return codigo_vigente(estancia_id, datetime.now(UTC))


@router.post("/asistencias/{asistencia_id}/entrada")
def registrar_entrada(
    asistencia_id: int,
    datos: DatosMarca,
    usuario: UsuarioActual,
    db: Db,
    request: Request,
) -> AsistenciaLectura:
    return registrar_marca("entrada", asistencia_id, datos, usuario, db, request)


@router.post("/asistencias/{asistencia_id}/salida")
def registrar_salida(
    asistencia_id: int,
    datos: DatosMarca,
    usuario: UsuarioActual,
    db: Db,
    request: Request,
) -> AsistenciaLectura:
    return registrar_marca("salida", asistencia_id, datos, usuario, db, request)