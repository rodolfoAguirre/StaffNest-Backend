import os
from getpass import getpass
from uuid import uuid4

import httpx
import pytest
from datetime import date, datetime, timedelta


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
        # ("asistente.norte", 6, {"sala_id": None}, 403), # Para prueba de endpoint de roles de usuario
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


@pytest.mark.parametrize(
    "catalogo",
    ["tipos-personal", "tipos-solicitud", "tipos-incidente"],
)
def test_lectura_catalogos(api, sesion_dummy, catalogo):
    ruta = f"/api/v1/catalogos/{catalogo}"
    assert api.get(ruta).status_code == 401

    referencia = None
    for cuenta in (
        "empleado.norte",
        "asistente.norte",
        "responsable.norte",
        "presidente",
    ):
        respuesta = api.get(ruta, headers=sesion_dummy(cuenta))
        assert respuesta.status_code == 200, f"{cuenta}: {respuesta.status_code}"

        opciones = respuesta.json()
        assert isinstance(opciones, list)
        for opcion in opciones:
            assert set(opcion) == {"id", "nombre"}
            assert isinstance(opcion["id"], int)
            assert isinstance(opcion["nombre"], str)

        if referencia is None:
            referencia = opciones
        else:
            assert opciones == referencia

ESTANCIAS = "/api/v1/estancias"


@pytest.mark.parametrize("ruta", [ESTANCIAS, f"{ESTANCIAS}/4"])
def test_estancias_requieren_sesion(api, ruta):
    assert api.get(ruta).status_code == 401


@pytest.mark.parametrize(
    ("cuenta", "propia", "ajena"),
    [
        ("empleado.norte", 4, 5),
        ("responsable.norte", 4, 5),
        ("asistente.norte", 4, 5),
        ("responsable.sur", 5, 4),
    ],
)
def test_estancias_alcance_local(api, sesion_dummy, cuenta, propia, ajena):
    headers = sesion_dummy(cuenta)

    assert api.get(ESTANCIAS, headers=headers).status_code == 403

    detalle = api.get(f"{ESTANCIAS}/{propia}", headers=headers)
    assert detalle.status_code == 200
    assert detalle.json()["id"] == propia
    assert set(detalle.json()) == {
        "id", "nombre", "calle", "numero_exterior", "colonia",
        "codigo_postal", "ciudad", "municipio", "estado",
    }

    fuera = api.get(f"{ESTANCIAS}/{ajena}", headers=headers)
    inexistente = api.get(f"{ESTANCIAS}/-1", headers=headers)
    assert fuera.status_code == inexistente.status_code == 404
    assert fuera.json() == inexistente.json()


def test_estancias_presidente(api, sesion_dummy):
    headers = sesion_dummy("presidente")

    listado = api.get(ESTANCIAS, headers=headers, params={"limite": 100})
    assert listado.status_code == 200
    filas = listado.json()
    assert {4, 5} <= {fila["id"] for fila in filas}
    assert all(set(fila) == {"id", "nombre"} for fila in filas)

    for estancia_id in (4, 5):
        detalle = api.get(f"{ESTANCIAS}/{estancia_id}", headers=headers)
        assert detalle.status_code == 200
        assert detalle.json()["id"] == estancia_id

    assert api.get(f"{ESTANCIAS}/-1", headers=headers).status_code == 404


def test_autoridades_de_estancia_propia(api, sesion_dummy):
    headers = sesion_dummy("empleado.norte")
    respuesta = api.get(f"{ESTANCIAS}/4/autoridades", headers=headers)
    assert respuesta.status_code == 200

    autoridades = respuesta.json()
    por_correo = {persona["correo"]: persona["rol"] for persona in autoridades}

    assert por_correo["responsable.norte@staffnest.test"] == "responsable"
    assert por_correo["asistente.norte@staffnest.test"] == "asistente"
    assert "responsable.sur@staffnest.test" not in por_correo
    assert "empleado.norte@staffnest.test" not in por_correo

    for persona in autoridades:
        assert set(persona) == {"nombre", "apellido", "correo", "rol"}
        assert persona["rol"] in {"responsable", "asistente"}


def test_autoridades_fuera_de_estancia(api, sesion_dummy):
    headers = sesion_dummy("empleado.norte")
    ajena = api.get(f"{ESTANCIAS}/5/autoridades", headers=headers)
    inexistente = api.get(f"{ESTANCIAS}/-1/autoridades", headers=headers)

    assert ajena.status_code == inexistente.status_code == 404
    assert ajena.json() == inexistente.json()


@pytest.mark.parametrize("cuenta", ["responsable.norte", "asistente.norte", "presidente"])
def test_autoridades_requiere_rol_empleado(api, sesion_dummy, cuenta):
    respuesta = api.get(f"{ESTANCIAS}/4/autoridades", headers=sesion_dummy(cuenta))
    assert respuesta.status_code == 403


def test_autoridades_sin_sesion(api):
    assert api.get(f"{ESTANCIAS}/4/autoridades").status_code == 401


@pytest.mark.parametrize(
    ("cuenta", "campos"),
    [
        ("empleado.norte", {"id", "nombre"}),
        ("responsable.norte", {"id", "nombre", "min_personal_requerido"}),
        ("presidente", {"id", "nombre", "min_personal_requerido"}),
    ],
)
def test_salas_campos_y_estancia(api, sesion_dummy, cuenta, campos):
    respuesta = api.get(f"{ESTANCIAS}/4/salas", headers=sesion_dummy(cuenta))
    assert respuesta.status_code == 200

    salas = respuesta.json()
    por_nombre = {s["nombre"]: s for s in salas}
    assert "Sala prueba Norte" in por_nombre
    assert "Sala prueba Sur" not in por_nombre
    assert all(set(s) == campos for s in salas)

    if "min_personal_requerido" in campos:
        assert por_nombre["Sala prueba Norte"]["min_personal_requerido"] == 2


def test_salas_alcance(api, sesion_dummy):
    ruta = f"{ESTANCIAS}/5/salas"
    assert api.get(ruta).status_code == 401
    assert api.get(ruta, headers=sesion_dummy("responsable.norte")).status_code == 404

    global_ = api.get(ruta, headers=sesion_dummy("presidente"))
    assert global_.status_code == 200
    assert "Sala prueba Sur" in {s["nombre"] for s in global_.json()}


def test_salas_permiso_delegado(api, sesion_dummy):
    responsable = sesion_dummy("responsable.norte")
    asistente = sesion_dummy("asistente.norte")
    concesion = "/api/v1/usuarios/5/permisos/sala.ver"
    ruta = f"{ESTANCIAS}/4/salas"

    permisos = api.get("/api/v1/usuarios/5/permisos", headers=responsable)
    assert permisos.status_code == 200
    tenia_permiso = any(p["clave"] == "sala.ver" for p in permisos.json())

    try:
        assert api.delete(concesion, headers=responsable).status_code == 204
        assert api.get(ruta, headers=asistente).status_code == 403

        assert api.put(concesion, headers=responsable).status_code == 204
        lectura = api.get(ruta, headers=asistente)
        assert lectura.status_code == 200
        norte = next(s for s in lectura.json() if s["nombre"] == "Sala prueba Norte")
        assert norte["min_personal_requerido"] == 2
        assert api.get(f"{ESTANCIAS}/5/salas", headers=asistente).status_code == 404
    finally:
        metodo = "PUT" if tenia_permiso else "DELETE"
        api.request(metodo, concesion, headers=responsable).raise_for_status()


def test_crear_sala_requiere_sesion_y_estancia_propia(api, sesion_dummy):
    ruta = f"{ESTANCIAS}/4/salas"
    datos = {
        "nombre": f"Sala prueba {uuid4().hex[:8]}",
        "min_personal_requerido": 2,
    }

    esperar(api.post(ruta, json=datos), 401)
    esperar(api.post(ruta, headers=sesion_dummy("empleado.norte"), json=datos), 403)
    esperar(api.post(ruta, headers=sesion_dummy("responsable.sur"), json=datos), 404)


def test_ciclo_escritura_salas(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    sur = sesion_dummy("responsable.sur")
    empleado = sesion_dummy("empleado.norte")
    listado = f"{ESTANCIAS}/4/salas"
    datos = {
        "nombre": f"Sala prueba {uuid4().hex[:8]}",
        "min_personal_requerido": 2,
    }

    esperar(api.post(listado, headers=norte, json={
        **datos, "min_personal_requerido": -1,
    }), 422)

    creada = esperar(api.post(listado, headers=norte, json=datos), 201).json()
    sala_id = creada["id"]
    ruta = f"/api/v1/salas/{sala_id}"
    eliminada = False

    try:
        assert creada["nombre"] == datos["nombre"]
        assert creada["min_personal_requerido"] == 2

        cambio = {"min_personal_requerido": 0}
        for headers, estado in (({}, 401), (empleado, 403), (sur, 404)):
            esperar(api.patch(ruta, headers=headers, json=cambio), estado)
            esperar(api.delete(ruta, headers=headers), estado)

        for invalido in (
            {},
            {"nombre": "   "},
            {"min_personal_requerido": -1},
            {"estancia_id": 5},
        ):
            esperar(api.patch(ruta, headers=norte, json=invalido), 422)

        editada = esperar(api.patch(ruta, headers=norte, json=cambio), 200).json()
        assert editada["nombre"] == datos["nombre"]
        assert editada["min_personal_requerido"] == 0

        salas = esperar(api.get(listado, headers=norte), 200).json()
        guardada = next(sala for sala in salas if sala["id"] == sala_id)
        assert guardada["min_personal_requerido"] == 0

        esperar(api.delete(ruta, headers=norte), 204)
        eliminada = True

        salas = esperar(api.get(listado, headers=norte), 200).json()
        assert sala_id not in {sala["id"] for sala in salas}
    finally:
        if not eliminada:
            esperar(api.delete(ruta, headers=norte), 204)


def test_personal_estancia_acceso(api, sesion_dummy):
    norte = f"{ESTANCIAS}/4/personal"
    sur = f"{ESTANCIAS}/5/personal"
    responsable = sesion_dummy("responsable.norte")

    esperar(api.get(norte), 401)
    esperar(api.get(norte, headers=sesion_dummy("empleado.norte")), 403)
    esperar(api.get(sur, headers=responsable), 404)

    filas_norte = esperar(api.get(norte, headers=responsable), 200).json()
    assert 6 in {fila["id"] for fila in filas_norte}
    assert all(fila["estancia_id"] == 4 for fila in filas_norte)
    assert all("password" not in fila for fila in filas_norte)

    presidencia = sesion_dummy("presidente")
    filas_sur = esperar(api.get(sur, headers=presidencia), 200).json()
    assert 7 in {fila["id"] for fila in filas_sur}
    assert all(fila["estancia_id"] == 5 for fila in filas_sur)


def test_personal_estancia_filtros(api, sesion_dummy):
    ruta = f"{ESTANCIAS}/4/personal"
    headers = sesion_dummy("responsable.norte")

    filas = esperar(api.get(ruta, headers=headers, params={
        "estatus": "activo",
        "limite": 1,
        "referencia": "2026-11-24T12:00:00-06:00",
    }), 200).json()
    assert len(filas) == 1
    assert filas[0]["estatus"] == "activo"

    esperar(api.get(ruta, headers=headers, params={
        "referencia": "2026-11-24T12:00:00",
    }), 422)


TURNOS = "/api/v1/turno-templates"


def test_turno_templates_acceso(api, sesion_dummy):
    esperar(api.get(TURNOS), 401)
    for alias in ("empleado.norte", "presidente"):
        esperar(api.get(TURNOS, headers=sesion_dummy(alias)), 403)


def test_turno_templates_ciclo(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    sur = sesion_dummy("responsable.sur")
    usuario = esperar(api.get("/api/v1/sesiones/actual", headers=norte), 200).json()
    perfil = f"/api/v1/usuarios/{usuario['id']}"
    ruta_default = f"{perfil}/turno-default"
    default_anterior = esperar(api.get(perfil, headers=norte), 200).json()[
        "turno_template_id"
    ]

    datos = {
        "nombre": f"Nocturno {uuid4().hex[:8]}",
        "hora_inicio": "22:00:00",
        "hora_fin": "06:00:00",
        "tolerancia_inicio": 5,
        "tolerancia_fin": 10,
    }
    esperar(api.post(TURNOS, headers=norte, json={**datos, "hora_fin": "22:00:00"}), 422)
    esperar(api.post(TURNOS, headers=norte, json={**datos, "tolerancia_inicio": -1}), 422)

    creada = esperar(api.post(TURNOS, headers=norte, json=datos), 201).json()
    turno_id = creada["id"]
    ruta = f"{TURNOS}/{turno_id}"
    eliminada = False
    default_asignado = False
    try:
        assert creada["estancia_id"] == usuario["estancia_id"]
        propias = esperar(api.get(TURNOS, headers=norte), 200).json()
        ajenas = esperar(api.get(TURNOS, headers=sur), 200).json()
        assert turno_id in {t["id"] for t in propias}
        assert turno_id not in {t["id"] for t in ajenas}

        esperar(api.patch(ruta, headers=sur, json={"nombre": "Cambio"}), 404)
        esperar(api.delete(ruta, headers=sur), 404)
        esperar(api.patch(ruta, headers=norte, json={"estancia_id": 5}), 422)
        esperar(api.patch(ruta, headers=norte, json={"hora_inicio": "06:00:00"}), 422)

        editada = esperar(api.patch(ruta, headers=norte, json={
            "tolerancia_inicio": 0,
        }), 200).json()
        assert editada["tolerancia_inicio"] == 0
        assert editada["hora_fin"] == creada["hora_fin"]

        esperar(api.patch(ruta_default, headers=norte, json={
            "turno_template_id": turno_id,
        }), 200)
        default_asignado = True

        esperar(api.delete(ruta, headers=norte), 204)
        eliminada = True
        assert esperar(api.get(perfil, headers=norte), 200).json()["turno_template_id"] is None
        esperar(api.delete(ruta, headers=norte), 404)
    finally:
        if default_asignado:
            esperar(api.patch(ruta_default, headers=norte, json={
                "turno_template_id": default_anterior,
            }), 200)
        if not eliminada:
            esperar(api.delete(ruta, headers=norte), 204)



ASISTENCIAS = "/api/v1/asistencias"


def test_asistencias_permisos(api, sesion_dummy):
    esperar(api.get(ASISTENCIAS), 401)
    esperar(api.get(ASISTENCIAS, headers=sesion_dummy("asistente.norte")), 200)

    empleado = sesion_dummy("empleado.norte")
    esperar(api.post(f"{ASISTENCIAS}/rapida", headers=empleado, json={
        "usuario_id": 6,
    }), 403)
    filas = esperar(api.get(ASISTENCIAS, headers=empleado), 200).json()
    assert all(fila["usuario_id"] == 6 for fila in filas)


def test_asistencias_programacion_y_alcance(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    sur = sesion_dummy("responsable.sur")
    presidencia = sesion_dummy("presidente")
    datos = datos_alta("empleado")
    alta = esperar(api.post(USUARIOS, headers=norte, json=datos), 201).json()
    usuario_id = alta["usuario"]["id"]
    ruta_usuario = f"{USUARIOS}/{usuario_id}"

    try:
        empleado = iniciar_sesion(api, datos["correo"], alta["password_inicial"])
        fecha = date.today() + timedelta(days=7)
        manual = {
            "nombre": "Nocturno de prueba",
            "hora_inicio": "22:00:00",
            "hora_fin": "06:00:00",
            "tolerancia_inicio": 5,
            "tolerancia_fin": 10,
        }
        cuerpo = {
            "usuario_id": usuario_id,
            "fecha": fecha.isoformat(),
            "turno_manual": manual,
        }

        # El empleado temporal todavía no tiene turno por defecto.
        esperar(api.post(f"{ASISTENCIAS}/rapida", headers=norte,
                         json={"usuario_id": usuario_id}), 409)
        esperar(api.post(ASISTENCIAS, headers=sur, json=cuerpo), 404)
        creada = esperar(api.post(ASISTENCIAS, headers=norte, json=cuerpo), 201).json()
        ruta = f"{ASISTENCIAS}/{creada['id']}"

        assert creada["entrada"] is None
        assert creada["salida"] is None
        assert creada["estatus_entrada"] is None
        assert creada["turno_template_id"] is None
        inicio = datetime.fromisoformat(creada["inicio_programado"])
        fin = datetime.fromisoformat(creada["fin_programado"])
        assert inicio.utcoffset() == timedelta(0)
        assert fin - inicio == timedelta(hours=8)

        esperar(api.post(ASISTENCIAS, headers=norte, json=cuerpo), 409)
        esperar(api.get(ruta, headers=sur), 404)
        esperar(api.get(ruta, headers=sesion_dummy("empleado.norte")), 404)
        for headers in (empleado, norte, presidencia):
            detalle = esperar(api.get(ruta, headers=headers), 200).json()
            assert detalle["id"] == creada["id"]

        filas = esperar(api.get(ASISTENCIAS, headers=empleado), 200).json()
        assert {fila["id"] for fila in filas} == {creada["id"]}

        # El segundo turno empieza justo cuando termina el nocturno.
        contiguo = {
            **cuerpo,
            "fecha": (fecha + timedelta(days=1)).isoformat(),
            "turno_manual": {**manual, "hora_inicio": "06:00:00", "hora_fin": "10:00:00"},
        }
        esperar(api.post(ASISTENCIAS, headers=norte, json=contiguo), 201)
    finally:
        esperar(api.post(f"{ruta_usuario}/baja", headers=norte, json={
            "causa": "Fin de prueba de programación",
        }), 204)


def test_asistente_edita_perfil_por_rol(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    asistente = sesion_dummy("asistente.norte")

    alta = esperar(
        api.post(USUARIOS, headers=norte, json=datos_alta("empleado")), 201
    ).json()
    ruta = f"{USUARIOS}/{alta['usuario']['id']}"

    try:
        cambio = {"nombre": "Andrea", "apellido": "Editado"}
        esperar(api.patch(ruta, headers=asistente, json=cambio), 200)

        # Una petición con un campo prohibido se rechaza completa.
        esperar(api.patch(ruta, headers=asistente, json={
            "nombre": "Cambio rechazado", "sala_id": None,
        }), 403)

        perfil = esperar(api.get(ruta, headers=norte), 200).json()
        assert perfil["nombre"] == "Andrea"
        assert perfil["apellido"] == "Editado"

        # 7 es empleado de Sur y 5 es la propia asistente de Norte.
        for objetivo_id in (7, 5):
            esperar(api.patch(f"{USUARIOS}/{objetivo_id}",
                              headers=asistente, json=cambio), 404)

        esperar(api.patch(ruta, headers=asistente, json={
            "correo": "otro@staffnest.test",
        }), 422)
    finally:
        esperar(api.post(f"{ruta}/baja", headers=norte,
                         json={"causa": "Fin de prueba de edición"}), 204)

def test_modificar_asistencia_futura(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    sur = sesion_dummy("responsable.sur")
    asistente = sesion_dummy("asistente.norte")
    alta = esperar(api.post(USUARIOS, headers=norte, json=datos_alta()), 201).json()
    empleado_id = alta["usuario"]["id"]
    fecha = date.today() + timedelta(days=10)

    def programar_dia(dia):
        cuerpo = {
            "usuario_id": empleado_id,
            "fecha": dia.isoformat(),
            "turno_manual": {
                "nombre": "Matutino de prueba",
                "hora_inicio": "08:00:00",
                "hora_fin": "16:00:00",
                "tolerancia_inicio": 5,
                "tolerancia_fin": 0,
            },
        }
        return esperar(api.post(ASISTENCIAS, headers=norte, json=cuerpo), 201).json()

    try:
        primera = programar_dia(fecha)
        ocupada = fecha + timedelta(days=1)
        programar_dia(ocupada)
        ruta = f"{ASISTENCIAS}/{primera['id']}"
        cambio = {
            "operacion": "reprogramar",
            "fecha": ocupada.isoformat(),
            "motivo": "Ajuste de cobertura",
        }

        esperar(api.patch(ruta, headers=asistente, json=cambio), 403)
        esperar(api.patch(ruta, headers=sur, json=cambio), 404)
        esperar(api.patch(ruta, headers=norte, json=cambio), 409)
        actual = esperar(api.get(ruta, headers=norte), 200).json()
        assert actual["inicio_programado"] == primera["inicio_programado"]

        cambio["fecha"] = (fecha + timedelta(days=2)).isoformat()
        movida = esperar(api.patch(ruta, headers=norte, json=cambio), 200).json()
        assert movida["id"] == primera["id"]
        assert movida["nombre_turno"] == primera["nombre_turno"]
        assert (
            datetime.fromisoformat(movida["inicio_programado"])
            - datetime.fromisoformat(primera["inicio_programado"])
        ) == timedelta(days=2)

        # Una asistencia futura admite reprogramación, pero no corrección de marcas.
        esperar(api.patch(ruta, headers=norte, json={
            "operacion": "corregir_marcas",
            "entrada": None,
            "motivo": "Prueba de ventana",
        }), 409)

        motivo = {"motivo": "Cancelación de cobertura"}
        esperar(api.request("DELETE", ruta, headers=sur, json=motivo), 404)
        esperar(api.request("DELETE", ruta, headers=norte, json=motivo), 204)
        esperar(api.get(ruta, headers=norte), 404)
    finally:
        esperar(api.post(f"{USUARIOS}/{empleado_id}/baja", headers=norte, json={
            "causa": "Fin de prueba de asistencias",
        }), 204)


AUSENCIAS = "/api/v1/ausencias"


def test_ausencias_permisos(api, sesion_dummy):
    esperar(api.get(AUSENCIAS), 401)
    esperar(api.get(AUSENCIAS, headers=sesion_dummy("asistente.norte")), 403)

    empleado = sesion_dummy("empleado.norte")
    sur = sesion_dummy("responsable.sur")
    presidencia = sesion_dummy("presidente")
    fecha = (date.today() + timedelta(days=10)).isoformat()
    cuerpo = {
        "usuario_id": 6,
        "tipo": "permiso",
        "fecha_inicio": fecha,
        "fecha_fin": fecha,
    }

    esperar(api.post(AUSENCIAS, headers=empleado, json=cuerpo), 403)
    esperar(api.post(AUSENCIAS, headers=presidencia, json=cuerpo), 403)
    esperar(api.post(AUSENCIAS, headers=sur, json=cuerpo), 404)

    filas = esperar(api.get(AUSENCIAS, headers=empleado), 200).json()
    assert all(fila["usuario_id"] == 6 for fila in filas)


def test_ausencias_ciclo_y_turno_nocturno(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    sur = sesion_dummy("responsable.sur")
    presidencia = sesion_dummy("presidente")
    otro_empleado = sesion_dummy("empleado.norte")
    datos = datos_alta("empleado")
    alta = esperar(api.post(USUARIOS, headers=norte, json=datos), 201).json()
    empleado_id = alta["usuario"]["id"]
    ruta_usuario = f"{USUARIOS}/{empleado_id}"

    try:
        propio = iniciar_sesion(api, datos["correo"], alta["password_inicial"])
        primer_dia = date.today() + timedelta(days=10)
        segundo_dia = primer_dia + timedelta(days=1)

        turno = {
            "usuario_id": empleado_id,
            "fecha": primer_dia.isoformat(),
            "turno_manual": {
                "nombre": "Nocturno para probar ausencia",
                "hora_inicio": "22:00:00",
                "hora_fin": "06:00:00",
                "tolerancia_inicio": 5,
                "tolerancia_fin": 0,
            },
        }
        asistencia = esperar(api.post(ASISTENCIAS, headers=norte, json=turno), 201).json()
        ruta_turno = f"{ASISTENCIAS}/{asistencia['id']}"

        cuerpo = {
            "usuario_id": empleado_id,
            "tipo": "permiso",
            "fecha_inicio": segundo_dia.isoformat(),
            "fecha_fin": segundo_dia.isoformat(),
        }
        creada = esperar(api.post(AUSENCIAS, headers=norte, json=cuerpo), 201).json()
        ruta = f"{AUSENCIAS}/{creada['id']}"
        assert creada["fecha_inicio"] == creada["fecha_fin"]
        assert creada["solicitud_id"] is None

        for headers in (norte, propio, presidencia):
            esperar(api.get(ruta, headers=headers), 200)
        for headers in (sur, otro_empleado):
            esperar(api.get(ruta, headers=headers), 404)

        esperar(api.get(ruta_turno, headers=norte), 404)
        esperar(api.post(ASISTENCIAS, headers=norte, json=turno), 409)
        esperar(api.post(AUSENCIAS, headers=norte, json=cuerpo), 409)

        esperar(api.patch(ruta, headers=sur, json={"tipo": "vacaciones"}), 404)
        editada = esperar(
            api.patch(ruta, headers=norte, json={"tipo": "vacaciones"}), 200
        ).json()
        assert editada["tipo"] == "vacaciones"

        esperar(api.delete(ruta, headers=norte), 204)
        esperar(api.get(ruta, headers=norte), 404)
        esperar(api.get(ruta_turno, headers=norte), 404)

        # Tras la revocación se puede volver a programar de forma explícita.
        esperar(api.post(ASISTENCIAS, headers=norte, json=turno), 201)
    finally:
        esperar(api.post(f"{ruta_usuario}/baja", headers=norte, json={
            "causa": "Fin de prueba de ausencias",
        }), 204)


def test_codigo_asistencia_acceso(api, sesion_dummy):
    ruta = f"{ESTANCIAS}/4/codigo-asistencia"
    norte = sesion_dummy("responsable.norte")

    esperar(api.get(ruta), 401)
    esperar(api.get(ruta, headers=sesion_dummy("empleado.norte")), 403)
    esperar(api.get(ruta, headers=sesion_dummy("presidente")), 403)
    esperar(api.get(ruta, headers=sesion_dummy("responsable.sur")), 404)

    respuesta = esperar(api.get(ruta, headers=norte), 200)
    datos = respuesta.json()
    assert respuesta.headers["Cache-Control"] == "no-store"
    assert len(datos["codigo"]) == 5 and datos["codigo"].isdigit()
    inicio = datetime.fromisoformat(datos["valido_desde"])
    fin = datetime.fromisoformat(datos["valido_hasta"])
    assert fin - inicio == timedelta(seconds=180)

    otra = esperar(api.get(ruta, headers=norte), 200).json()
    if otra["valido_desde"] == datos["valido_desde"]:
        assert otra == datos


def test_entrada_salida_asistencia(api, sesion_dummy):
    from zoneinfo import ZoneInfo

    norte = sesion_dummy("responsable.norte")
    datos = datos_alta("empleado")
    alta = esperar(api.post(USUARIOS, headers=norte, json=datos), 201).json()
    usuario_id = alta["usuario"]["id"]
    ruta_usuario = f"{USUARIOS}/{usuario_id}"
    ruta_codigo = f"{ESTANCIAS}/4/codigo-asistencia"

    def cuerpo_marca():
        # Obtener el código justo antes de marcar reduce fallos al rotar.
        vigente = esperar(api.get(ruta_codigo, headers=norte), 200).json()
        return {
            "codigo": vigente["codigo"],
            "latitud": 25.7000,
            "longitud": -100.3000,
        }

    try:
        empleado = iniciar_sesion(api, datos["correo"], alta["password_inicial"])
        local = datetime.now(ZoneInfo("America/Monterrey"))
        # Turno de hoy que cubre la hora de la prueba, incluso cerca de medianoche.
        inicio = local.replace(minute=0, second=0, microsecond=0)
        fin = inicio + timedelta(hours=2)
        turno = {
            "usuario_id": usuario_id,
            "fecha": inicio.date().isoformat(),
            "turno_manual": {
                "nombre": "Prueba de marcas",
                "hora_inicio": inicio.strftime("%H:%M:%S"),
                "hora_fin": fin.strftime("%H:%M:%S"),
                "tolerancia_inicio": 5,
                "tolerancia_fin": 0,
            },
        }
        creada = esperar(api.post(ASISTENCIAS, headers=norte, json=turno), 201).json()
        ruta = f"{ASISTENCIAS}/{creada['id']}"

        esperar(api.post(f"{ruta}/salida", headers=empleado, json=cuerpo_marca()), 409)
        esperar(api.post(f"{ruta}/entrada", headers=sesion_dummy("empleado.norte"),
                         json=cuerpo_marca()), 404)

        lejos = {**cuerpo_marca(), "latitud": 0, "longitud": 0}
        esperar(api.post(f"{ruta}/entrada", headers=empleado, json=lejos), 403)

        entrada = esperar(api.post(f"{ruta}/entrada", headers=empleado,
                                   json=cuerpo_marca()), 200).json()
        assert entrada["entrada"] is not None
        assert entrada["salida"] is None
        assert entrada["estatus_entrada"] in {
            "entrada_temprana", "a_tiempo", "entrada_tardia",
        }
        repetida = esperar(api.post(f"{ruta}/entrada", headers=empleado,
                                    json=cuerpo_marca()), 200).json()
        assert repetida["entrada"] == entrada["entrada"]

        salida = esperar(api.post(f"{ruta}/salida", headers=empleado,
                                  json=cuerpo_marca()), 200).json()
        assert datetime.fromisoformat(salida["salida"]) >= datetime.fromisoformat(
            entrada["entrada"]
        )
        repetida = esperar(api.post(f"{ruta}/salida", headers=empleado,
                                    json=cuerpo_marca()), 200).json()
        assert repetida["salida"] == salida["salida"]
    finally:
        # Una entrada abierta impide la baja. Si falló después del check-in,
        # conserva el error original y deja identificada la cuenta de prueba.
        baja = api.post(f"{ruta_usuario}/baja", headers=norte,
                        json={"causa": "Fin de prueba de marcas"})
        if baja.status_code != 204:
            print(f"Limpieza pendiente para usuario de prueba {usuario_id}: {baja.status_code}")


def test_perfil_propio_edicion(api, sesion_dummy):
    norte = sesion_dummy("responsable.norte")
    datos = datos_alta("empleado")
    alta = esperar(api.post(USUARIOS, headers=norte, json=datos), 201).json()
    usuario_id = alta["usuario"]["id"]
    ruta = f"{USUARIOS}/me"

    try:
        empleado = iniciar_sesion(api, datos["correo"], alta["password_inicial"])

        editado = esperar(api.patch(ruta, headers=empleado, json={
            "nombre": "  Andrea  ",
        }), 200).json()
        assert editado["id"] == usuario_id
        assert editado["nombre"] == "Andrea"
        assert editado["apellido"] == datos["apellido"]

        for invalido in (
            {},
            {"nombre": None},
            {"apellido": "   "},
            {"correo": "otro@staffnest.test"},
            {"rol": "responsable"},
            {"nombre": "Cambio rechazado", "usuario_id": 6},
        ):
            esperar(api.patch(ruta, headers=empleado, json=invalido), 422)

        perfil = esperar(api.get(f"{USUARIOS}/{usuario_id}", headers=norte), 200).json()
        assert perfil["nombre"] == "Andrea"
        assert perfil["correo"] == datos["correo"]
    finally:
        esperar(api.post(f"{USUARIOS}/{usuario_id}/baja", headers=norte, json={
            "causa": "Fin de prueba de perfil propio",
        }), 204)


def test_perfil_propio_requiere_empleado(api, sesion_dummy):
    ruta = f"{USUARIOS}/me"
    cambio = {"nombre": "Nombre de prueba"}

    esperar(api.patch(ruta, json=cambio), 401)
    for alias in ("asistente.norte", "responsable.norte", "presidente"):
        esperar(api.patch(ruta, headers=sesion_dummy(alias), json=cambio), 403)


def test_programacion_responsable_y_asistente(api, sesion_dummy):
    rosa = sesion_dummy("responsable.norte")
    andrea = sesion_dummy("asistente.norte")
    sur = sesion_dummy("responsable.sur")

    rosa_id = esperar(api.get(f"{SESIONES}/actual", headers=rosa), 200).json()["id"]
    andrea_id = esperar(api.get(f"{SESIONES}/actual", headers=andrea), 200).json()["id"]

    turno = {
        "nombre": "Turno de prueba para bitácora",
        "hora_inicio": "08:00:00",
        "hora_fin": "12:00:00",
        "tolerancia_inicio": 5,
        "tolerancia_fin": 0,
    }
    fecha_base = date.today() + timedelta(days=15)
    creadas = []

    try:
        for persona_id in (rosa_id, andrea_id):
            for dias in range(14):
                fecha = fecha_base + timedelta(days=dias)
                cuerpo = {
                    "usuario_id": persona_id,
                    "fecha": fecha.isoformat(),
                    "turno_manual": turno,
                }
                respuesta = api.post(ASISTENCIAS, headers=rosa, json=cuerpo)
                if respuesta.status_code != 409:
                    break

            creada = esperar(respuesta, 201).json()
            ruta = f"{ASISTENCIAS}/{creada['id']}"
            creadas.append(ruta)
            assert creada["usuario_id"] == persona_id

            # Reprogramar el mismo día con otras horas también comprueba
            # que el PATCH admite al responsable y al asistente como titulares.
            cambio = {
                "operacion": "reprogramar",
                "fecha": fecha.isoformat(),
                "turno_manual": {
                    **turno,
                    "hora_inicio": "09:00:00",
                    "hora_fin": "11:00:00",
                },
                "motivo": "Ajuste de horario de prueba",
            }
            esperar(api.patch(ruta, headers=rosa, json=cambio), 200)
            esperar(api.get(ruta, headers=sur), 404)

            if persona_id == andrea_id:
                propia = esperar(api.get(ruta, headers=andrea), 200).json()
                assert propia["usuario_id"] == andrea_id

                # El responsable de otra estancia tampoco puede programar a Andrea.
                esperar(api.post(ASISTENCIAS, headers=sur, json=cuerpo), 404)
    finally:
        for ruta in creadas:
            esperar(api.request(
                "DELETE", ruta, headers=rosa,
                json={"motivo": "Fin de prueba de programación"},
            ), 204)