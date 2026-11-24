from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.dependencias import Db, usuario_actual
from app.models.incidente import TipoIncidente
from app.models.solicitud import TipoSolicitud
from app.models.tipo_personal import TipoPersonal


router = APIRouter(
    prefix="/api/v1/catalogos",
    tags=["Catálogos"],
    dependencies=[Depends(usuario_actual)],
)


class OpcionCatalogo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


@router.get("/tipos-personal", response_model=list[OpcionCatalogo])
def listar_tipos_personal(db: Db):
    consulta = select(TipoPersonal).order_by(TipoPersonal.nombre)
    return db.scalars(consulta).all()


@router.get("/tipos-solicitud", response_model=list[OpcionCatalogo])
def listar_tipos_solicitud(db: Db):
    consulta = select(TipoSolicitud).order_by(TipoSolicitud.nombre)
    return db.scalars(consulta).all()


@router.get("/tipos-incidente", response_model=list[OpcionCatalogo])
def listar_tipos_incidente(db: Db):
    consulta = select(TipoIncidente).order_by(TipoIncidente.nombre)
    return db.scalars(consulta).all()