import os
from getpass import getpass

import httpx
import pytest


CATALOGO = "/api/v1/permisos"
CONCESIONES_NORTE = "/api/v1/usuarios/5/permisos"


@pytest.fixture(scope="module")
def api():
    url = os.getenv("STAFFNEST_TEST_URL", "http://localhost:8000")
    with httpx.Client(base_url=url, timeout=10) as cliente:
        yield cliente


@pytest.fixture(scope="module")
def autenticar(api):
    password = getpass("Contraseña de las cuentas de prueba: ")
    sesiones = {}

    def headers(cuenta):
        if cuenta not in sesiones:
            correo = f"{cuenta}@staffnest.test"
            respuesta = api.post(
                "/api/v1/sesiones",
                json={"correo": correo, "password": password},
            )
            assert respuesta.status_code == 201, (
                f"Login de {correo}: esperaba 201, recibí {respuesta.status_code}"
            )
            token = respuesta.json()["access_token"]
            sesiones[cuenta] = {"Authorization": f"Bearer {token}"}

        return sesiones[cuenta]

    return headers


@pytest.mark.parametrize("ruta", [CATALOGO, CONCESIONES_NORTE])
def test_requiere_sesion(api, ruta):
    assert api.get(ruta).status_code == 401


@pytest.mark.parametrize("cuenta", ["responsable.norte", "presidente"])
def test_catalogo_permitido(api, autenticar, cuenta):
    respuesta = api.get(CATALOGO, headers=autenticar(cuenta))
    assert respuesta.status_code == 200, respuesta.text

    permisos = respuesta.json()
    assert isinstance(permisos, list)
    for permiso in permisos:
        assert set(permiso) == {"clave", "descripcion"}


@pytest.mark.parametrize("cuenta", ["asistente.norte", "empleado.norte"])
def test_catalogo_denegado(api, autenticar, cuenta):
    assert api.get(CATALOGO, headers=autenticar(cuenta)).status_code == 403


@pytest.mark.parametrize(
    "cuenta", ["responsable.norte", "asistente.norte", "presidente"]
)
def test_asistente_sin_concesiones(api, autenticar, cuenta):
    respuesta = api.get(CONCESIONES_NORTE, headers=autenticar(cuenta))
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == []


def test_responsable_de_otra_estancia(api, autenticar):
    respuesta = api.get(CONCESIONES_NORTE, headers=autenticar("responsable.sur"))
    assert respuesta.status_code == 404


def test_asistente_no_puede_consultar_otro_usuario(api, autenticar):
    respuesta = api.get(
        "/api/v1/usuarios/6/permisos",
        headers=autenticar("asistente.norte"),
    )
    assert respuesta.status_code == 403


def test_empleado_no_puede_consultar_concesiones(api, autenticar):
    respuesta = api.get(CONCESIONES_NORTE, headers=autenticar("empleado.norte"))
    assert respuesta.status_code == 403



CLAVE_PRUEBA = "personal.ver"
RUTA_CONCESION = f"{CONCESIONES_NORTE}/{CLAVE_PRUEBA}"


def permisos_del_asistente(api, headers):
    respuesta = api.get(CONCESIONES_NORTE, headers=headers)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def test_conceder_y_retirar_permiso(api, autenticar):
    responsable = autenticar("responsable.norte")
    asistente = autenticar("asistente.norte")

    catalogo = api.get(CATALOGO, headers=responsable)
    assert catalogo.status_code == 200, catalogo.text
    permiso = next(
        (item for item in catalogo.json() if item["clave"] == CLAVE_PRUEBA),
        None,
    )
    assert permiso is not None, f"Falta {CLAVE_PRUEBA} en el catálogo"

    permisos_iniciales = permisos_del_asistente(api, asistente)
    metodo_restauracion = "PUT" if permiso in permisos_iniciales else "DELETE"

    try:
        respuesta = api.delete(RUTA_CONCESION, headers=responsable)
        assert respuesta.status_code == 204, respuesta.text
        assert permiso not in permisos_del_asistente(api, asistente)

        for _ in range(2):
            respuesta = api.put(RUTA_CONCESION, headers=responsable)
            assert respuesta.status_code == 204, respuesta.text
            assert respuesta.content == b""

        concedidos = permisos_del_asistente(api, asistente)
        assert [item for item in concedidos if item["clave"] == CLAVE_PRUEBA] == [
            permiso
        ]

        for _ in range(2):
            respuesta = api.delete(RUTA_CONCESION, headers=responsable)
            assert respuesta.status_code == 204, respuesta.text
            assert respuesta.content == b""

        assert all(
            item["clave"] != CLAVE_PRUEBA
            for item in permisos_del_asistente(api, asistente)
        )
    finally:
        api.request(metodo_restauracion, RUTA_CONCESION, headers=responsable).raise_for_status()


@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
@pytest.mark.parametrize(
    ("cuenta", "estado"),
    [
        (None, 401),
        ("asistente.norte", 403),
        ("empleado.norte", 403),
        ("presidente", 403),
        ("responsable.sur", 404),
    ],
)
def test_escritura_de_permiso_denegada(api, autenticar, metodo, cuenta, estado):
    headers = autenticar(cuenta) if cuenta else None
    respuesta = api.request(metodo, RUTA_CONCESION, headers=headers)
    assert respuesta.status_code == estado, respuesta.text


@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
@pytest.mark.parametrize(
    "ruta",
    [
        f"{CONCESIONES_NORTE}/permiso.inexistente.prueba",
        f"/api/v1/usuarios/6/permisos/{CLAVE_PRUEBA}",
    ],
    ids=["clave-inexistente", "usuario-no-asistente"],
)
def test_escritura_de_permiso_no_encontrado(api, autenticar, metodo, ruta):
    respuesta = api.request(metodo, ruta, headers=autenticar("responsable.norte"))
    assert respuesta.status_code == 404, respuesta.text