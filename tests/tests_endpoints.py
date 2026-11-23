import os
from getpass import getpass
from uuid import uuid4

import httpx
import pytest


@pytest.fixture(scope="module")
def api():
    url = os.getenv("STAFFNEST_TEST_URL", "http://localhost:8000")
    with httpx.Client(base_url=url, timeout=10) as client:
        yield client


@pytest.fixture(scope="module")
def password():
    return getpass("Contraseña de las cuentas de prueba: ")


def iniciar_sesion(api, correo, password):
    respuesta = api.post(
        "/api/v1/sesiones",
        json={"correo": correo, "password": password},
    )
    assert respuesta.status_code == 201, (
        f"Login de {correo}: esperaba 201 y recibí {respuesta.status_code}"
    )
    return {"Authorization": f"Bearer {respuesta.json()['access_token']}"}


def comprobar_campos(usuario):
    campos_internos = {
        "password",
        "intentos_fallidos",
        "bloqueado_hasta",
        "ultimo_fallo_en",
    }
    assert campos_internos.isdisjoint(usuario)


def test_sin_sesion(api):
    assert api.get("/api/v1/usuarios").status_code == 401
    assert api.get("/api/v1/usuarios/6").status_code == 401


def test_responsable_norte(api, password):
    headers = iniciar_sesion(api, "responsable.norte@staffnest.test", password)

    listado = api.get("/api/v1/usuarios?limite=100", headers=headers)
    assert listado.status_code == 200
    usuarios = listado.json()
    assert 6 in {usuario["id"] for usuario in usuarios}
    for usuario in usuarios:
        assert usuario["estancia_id"] == 4
        comprobar_campos(usuario)

    propio = api.get("/api/v1/usuarios/6", headers=headers)
    assert propio.status_code == 200
    assert propio.json()["id"] == 6
    comprobar_campos(propio.json())

    otra_estancia = api.get("/api/v1/usuarios/7", headers=headers)
    assert otra_estancia.status_code == 404


def test_presidente(api, password):
    headers = iniciar_sesion(api, "presidente@staffnest.test", password)

    listado = api.get("/api/v1/usuarios?limite=100", headers=headers)
    assert listado.status_code == 200
    usuarios = listado.json()
    assert {6, 7} <= {usuario["id"] for usuario in usuarios}
    for usuario in usuarios:
        comprobar_campos(usuario)

    detalle = api.get("/api/v1/usuarios/7", headers=headers)
    assert detalle.status_code == 200
    assert detalle.json()["id"] == 7
    comprobar_campos(detalle.json())


def test_asistente(api, password):
    headers = iniciar_sesion(api, "asistente.norte@staffnest.test", password)

    assert api.get("/api/v1/usuarios", headers=headers).status_code == 403
    assert api.get("/api/v1/usuarios/6", headers=headers).status_code == 403

USUARIOS = "/api/v1/usuarios"
SESIONES = "/api/v1/sesiones"


@pytest.fixture(scope="module")
def sesion_dummy(api, password):
    sesiones = {}

    def autenticar(alias):
        if alias not in sesiones:
            correo = f"{alias}@staffnest.test"
            sesiones[alias] = iniciar_sesion(api, correo, password)
        return sesiones[alias]

    return autenticar


def datos_alta(rol="empleado"):
    return {
        "nombre": "Prueba",
        "apellido": "Automatica",
        "correo": f"prueba.{uuid4().hex}@staffnest.test",
        "rol": rol,
    }


def esperar(respuesta, estado):
    # Una respuesta de alta o login puede contener credenciales.
    # Reportamos la ruta y el código sin imprimir el cuerpo.
    if respuesta.status_code != estado:
        pytest.fail(
            f"{respuesta.request.method} {respuesta.request.url.path}: "
            f"esperaba {estado}, recibí {respuesta.status_code}",
            pytrace=False,
        )
    return respuesta


def intentar_login(api, correo, clave):
    return api.post(SESIONES, json={"correo": correo, "password": clave})


def test_ciclo_alta_edicion_traslado_reingreso_baja(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    sur = sesion_dummy("responsable.sur")
    datos = datos_alta("asistente")

    alta = esperar(api.post(USUARIOS, headers=norte, json=datos), 201)
    assert "no-store" in alta.headers.get("Cache-Control", "")
    creado = alta.json()
    usuario_id = creado["usuario"]["id"]
    ruta = f"{USUARIOS}/{usuario_id}"
    clave_original = creado["password_inicial"]
    assert creado["usuario"]["estancia_id"] == 4
    assert creado["usuario"]["estatus"] == "activo"

    duplicado = esperar(api.post(USUARIOS, headers=norte, json=datos), 409)
    assert "password_inicial" not in duplicado.json()
    sesion_original = iniciar_sesion(api, datos["correo"], clave_original)

    # Un cambio real debe persistir y ser visible mediante el GET.
    esperar(api.patch(ruta, headers=norte, json={"nombre": "Andrea"}), 200)
    perfil = esperar(api.get(ruta, headers=norte), 200).json()
    assert perfil["nombre"] == "Andrea"
    assert perfil["correo"] == datos["correo"]
    assert "password_inicial" not in perfil
    assert "password" not in perfil

    # Dejamos un permiso real para probar que el traslado lo retira.
    esperar(api.put(f"{ruta}/permisos/personal.ver", headers=norte), 204)
    permisos = esperar(api.get(f"{ruta}/permisos", headers=sesion_original), 200)
    assert "personal.ver" in {p["clave"] for p in permisos.json()}

    traslado = {"estancia_destino_id": 5}
    esperar(api.post(f"{ruta}/traslado", headers=sur, json=traslado), 404)
    esperar(api.post(f"{ruta}/traslado", headers=norte, json=traslado), 204)

    esperar(api.get(ruta, headers=norte), 404)
    trasladado = esperar(api.get(ruta, headers=sur), 200).json()
    assert trasladado["estancia_id"] == 5
    assert trasladado["estatus"] == "transferido"
    esperar(api.get(f"{SESIONES}/actual", headers=sesion_original), 401)
    esperar(intentar_login(api, datos["correo"], clave_original), 401)

    # Solo destino puede reactivar. El nombre enviado conserva la edición.
    datos["nombre"] = "Andrea"
    esperar(api.post(USUARIOS, headers=norte, json=datos), 409)
    reingreso = esperar(api.post(USUARIOS, headers=sur, json=datos), 200)
    assert "no-store" in reingreso.headers.get("Cache-Control", "")
    reactivado = reingreso.json()
    assert reactivado["usuario"]["id"] == usuario_id
    assert reactivado["usuario"]["estatus"] == "activo"
    assert reactivado["usuario"]["estancia_id"] == 5

    # La cuenta ya está activa: aquí sí distinguimos revocación de JWT
    # y rotación de contraseña del simple bloqueo por estatus.
    esperar(api.get(f"{SESIONES}/actual", headers=sesion_original), 401)
    esperar(intentar_login(api, datos["correo"], clave_original), 401)
    clave_nueva = reactivado["password_inicial"]
    sesion_nueva = iniciar_sesion(api, datos["correo"], clave_nueva)
    permisos = esperar(api.get(f"{ruta}/permisos", headers=sesion_nueva), 200)
    assert permisos.json() == []

    baja = {"causa": "Fin de prueba automática"}
    esperar(api.post(f"{ruta}/baja", headers=sur, json={}), 422)
    esperar(api.post(f"{ruta}/baja", headers=norte, json=baja), 404)
    esperar(api.post(f"{ruta}/baja", headers=sur, json=baja), 204)
    assert esperar(api.get(ruta, headers=sur), 200).json()["estatus"] == "baja"
    esperar(api.get(f"{SESIONES}/actual", headers=sesion_nueva), 401)
    esperar(intentar_login(api, datos["correo"], clave_nueva), 401)
    esperar(api.post(USUARIOS, headers=sur, json=datos), 409)


@pytest.mark.parametrize(
    ("alias", "usuario_id", "cambios", "estado"),
    [
        ("responsable.norte", 6, {"correo": "cambio@staffnest.test"}, 422),
        ("responsable.norte", 6, {"rol": "responsable"}, 422),
        ("responsable.norte", 6, {}, 422),
        ("responsable.norte", 7, {"nombre": "Erik"}, 404),
        ("asistente.norte", 6, {"nombre": "Elena"}, 403),
        ("responsable.norte", 10, {"nombre": "Bruno"}, 409),  # baja
        ("responsable.sur", 11, {"nombre": "Tania"}, 409),   # transferido
    ],
)
def test_restricciones_edicion(api, sesion_dummy, alias, usuario_id, cambios, estado):
    respuesta = api.patch(
        f"{USUARIOS}/{usuario_id}", headers=sesion_dummy(alias), json=cambios
    )
    esperar(respuesta, estado)


def test_turno_default_solo_responsable_sobre_si_mismo(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    empleado = sesion_dummy("empleado.norte")
    ruta = f"{USUARIOS}/3/turno-default"
    turno_anterior = esperar(api.get(f"{USUARIOS}/3", headers=norte), 200).json()[
        "turno_template_id"
    ]

    esperar(api.patch(ruta, headers=norte, json={}), 422)
    esperar(api.patch(f"{USUARIOS}/4/turno-default", headers=norte,
                      json={"turno_template_id": None}), 403)
    esperar(api.patch(f"{USUARIOS}/6/turno-default", headers=empleado,
                      json={"turno_template_id": None}), 403)

    try:
        cambio = esperar(api.patch(ruta, headers=norte,
                                   json={"turno_template_id": None}), 200)
        assert cambio.json()["turno_template_id"] is None
        perfil = esperar(api.get(f"{USUARIOS}/3", headers=norte), 200)
        assert perfil.json()["turno_template_id"] is None
    finally:
        if turno_anterior is not None:
            esperar(api.patch(ruta, headers=norte,
                              json={"turno_template_id": turno_anterior}), 200)


def test_alta_delegada_a_asistente(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")

    # Crea su propio asistente para no modificar los permisos del dummy ID 5.
    datos = datos_alta("asistente")
    alta = esperar(api.post(USUARIOS, headers=norte, json=datos), 201).json()
    ruta_asistente = f"{USUARIOS}/{alta['usuario']['id']}"
    asistente = iniciar_sesion(api, datos["correo"], alta["password_inicial"])
    ruta_permiso = f"{ruta_asistente}/permisos/usuario.crear"
    empleado_id = None
    baja = {"causa": "Fin de prueba de delegación"}

    try:
        nuevo = datos_alta("empleado")
        esperar(api.post(USUARIOS, headers=asistente, json=nuevo), 403)
        esperar(api.put(ruta_permiso, headers=norte), 204)

        # Mismo token antes y después de conceder el permiso.
        esperar(api.post(USUARIOS, headers=asistente, json=datos_alta("asistente")), 403)
        creado = esperar(api.post(USUARIOS, headers=asistente, json=nuevo), 201)
        empleado = creado.json()["usuario"]
        empleado_id = empleado["id"]
        assert empleado["rol"] == "empleado"
        assert empleado["estancia_id"] == 4

        esperar(api.delete(ruta_permiso, headers=norte), 204)
        esperar(api.post(USUARIOS, headers=asistente, json=datos_alta()), 403)
    finally:
        if empleado_id is not None:
            esperar(api.post(f"{USUARIOS}/{empleado_id}/baja",
                             headers=norte, json=baja), 204)
        esperar(api.post(f"{ruta_asistente}/baja", headers=norte, json=baja), 204)