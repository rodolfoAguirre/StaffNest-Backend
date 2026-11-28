"""Carga datos iniciales de prueba sin modificar registros existentes.

Desde tests: python initial_test_seed.py
Docker: usa el contenedor staffnest-api en ejecución.
Local: usa el entorno Python del backend y sus variables POSTGRES_*.
"""

import argparse
import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

USUARIOS = [{'id': 1,
  'nombre': 'Responsable',
  'apellido': 'Prueba',
  'correo': 'responsable.prueba@example.com',
  'rol': 'responsable',
  'estatus': 'activo',
  'estancia_id': 1},
 {'id': 2,
  'nombre': 'Paula',
  'apellido': 'Prueba',
  'correo': 'presidente@staffnest.test',
  'rol': 'presidente',
  'estatus': 'activo',
  'estancia_id': None},
 {'id': 3,
  'nombre': 'Rosa',
  'apellido': 'Prueba',
  'correo': 'responsable.norte@staffnest.test',
  'rol': 'responsable',
  'estatus': 'activo',
  'estancia_id': 4},
 {'id': 4,
  'nombre': 'Raul',
  'apellido': 'Prueba',
  'correo': 'responsable.sur@staffnest.test',
  'rol': 'responsable',
  'estatus': 'activo',
  'estancia_id': 5},
 {'id': 5,
  'nombre': 'Andrea',
  'apellido': 'Prueba',
  'correo': 'asistente.norte@staffnest.test',
  'rol': 'asistente',
  'estatus': 'activo',
  'estancia_id': 4},
 {'id': 6,
  'nombre': 'Elena',
  'apellido': 'Prueba',
  'correo': 'empleado.norte@staffnest.test',
  'rol': 'empleado',
  'estatus': 'activo',
  'estancia_id': 4},
 {'id': 7,
  'nombre': 'Erik',
  'apellido': 'Prueba',
  'correo': 'empleado.sur@staffnest.test',
  'rol': 'empleado',
  'estatus': 'activo',
  'estancia_id': 5},
 {'id': 8,
  'nombre': 'Pablo',
  'apellido': 'Prueba',
  'correo': 'permiso.norte@staffnest.test',
  'rol': 'empleado',
  'estatus': 'en_permiso',
  'estancia_id': 4},
 {'id': 9,
  'nombre': 'Vero',
  'apellido': 'Prueba',
  'correo': 'vacaciones.norte@staffnest.test',
  'rol': 'empleado',
  'estatus': 'en_vacaciones',
  'estancia_id': 4},
 {'id': 10,
  'nombre': 'Bruno',
  'apellido': 'Prueba',
  'correo': 'baja.norte@staffnest.test',
  'rol': 'empleado',
  'estatus': 'baja',
  'estancia_id': 4},
 {'id': 11,
  'nombre': 'Tania',
  'apellido': 'Prueba',
  'correo': 'transferido.sur@staffnest.test',
  'rol': 'empleado',
  'estatus': 'transferido',
  'estancia_id': 5}]
PERMISOS = [['asistencia.crear', 'Programar asistencias'],
 ['asistencia.registrar',
  'Registrar manualmente entradas y salidas de empleados de la estancia mediante PATCH '
  '/asistencias/{id}'],
 ['asistencia.ver', 'Consultar turnos asignados y asistencias del personal de la estancia'],
 ['bitacora.crear', 'Crear una bitácora de una asistencia propia'],
 ['bitacora.editar', 'Editar una bitácora propia dentro del plazo permitido'],
 ['codigo_asistencia.ver', 'Consultar el código vigente de asistencia'],
 ['daily_task_set.crear', 'Crear conjuntos diarios de tareas'],
 ['daily_task_set.editar', 'Editar conjuntos diarios de tareas'],
 ['daily_task_set.ver', 'Consultar conjuntos diarios de tareas'],
 ['incidente.crear', 'Registrar incidentes'],
 ['incidente.gestionar', 'Gestionar el estado de incidentes'],
 ['incidente.ver', 'Consultar incidentes'],
 ['personal.ver', 'Consultar personal por turno en la estancia'],
 ['reporte_relevo.ver', 'Consultar el reporte de relevo'],
 ['sala.crear', 'Crear salas'],
 ['sala.editar', 'Editar salas'],
 ['sala.eliminar', 'Eliminar salas'],
 ['sala.ver', 'Consultar salas de la estancia'],
 ['solicitud.resolver', 'Resolver solicitudes según las reglas de cada tipo'],
 ['solicitud.ver', 'Consultar solicitudes de la estancia'],
 ['task.crear', 'Crear tareas'],
 ['task.editar', 'Editar tareas'],
 ['task.eliminar', 'Eliminar tareas'],
 ['task_set_template.crear', 'Crear plantillas de conjuntos de tareas'],
 ['task_set_template.editar', 'Editar plantillas de conjuntos de tareas'],
 ['task_set_template.eliminar', 'Eliminar plantillas de conjuntos de tareas'],
 ['task_set_template.ver', 'Consultar plantillas de conjuntos de tareas'],
 ['task_template.crear', 'Crear plantillas de tareas'],
 ['task_template.editar', 'Editar plantillas de tareas'],
 ['task_template.eliminar', 'Eliminar plantillas de tareas'],
 ['task_template.ver', 'Consultar plantillas de tareas'],
 ['turno_template.crear', 'Crear plantillas de turno'],
 ['turno_template.editar', 'Editar plantillas de turno'],
 ['turno_template.eliminar', 'Eliminar plantillas de turno'],
 ['turno_template.ver', 'Consultar plantillas de turno'],
 ['usuario.crear', 'Dar de alta empleados en la estancia'],
 ['usuario.modificar',
  'Modificar nombre, apellido, tipo de personal, estatus, sala y turno predeterminado de empleados '
  'y asistentes de la estancia']]
PERMISOS.append(['asistencias_tasks.ver', 'Consultar tareas de asistencias de la estancia'])

CATALOGOS = {
    "tipo_personal": ["Maestra", "Cocina", "Limpieza", "Administración"],
    "tipo_solicitud": [
        "Permiso", "Vacaciones", "Salida anticipada",
        "Aclaración de retraso", "Cambio de turno",
    ],
    "tipo_incidente": [
        "Falta de personal", "Conducta del personal",
        "Seguridad", "Infraestructura", "Otro",
    ],
}
ESTANCIAS = [
    {"id": 1, "nombre": "Estancia Prueba", "latitud": 25.6700, "longitud": -100.3100},
    {"id": 4, "nombre": "Estancia Norte", "latitud": 25.7400, "longitud": -100.3100},
    {"id": 5, "nombre": "Estancia Sur", "latitud": 25.6100, "longitud": -100.2800},
]
TABLAS = ("estancia", "tipo_personal", "tipo_solicitud", "tipo_incidente", "permiso", "usuario")


def cargar_entorno_local(raiz):
    sys.path.insert(0, str(raiz / "backend"))
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(raiz / ".env", override=False)
    load_dotenv(raiz / "backend" / ".env", override=False)


def poblar(db, password):
    from sqlalchemy import text
    from app.password_utils import hasher

    creados = dict.fromkeys(TABLAS, 0)
    # Evita colisiones entre seeds y altas mientras se ajustan las secuencias.
    db.execute(text("LOCK TABLE " + ", ".join(TABLAS) + " IN SHARE ROW EXCLUSIVE MODE"))

    def secuencia(tabla):
        nombre = db.scalar(text("SELECT pg_get_serial_sequence(:tabla, 'id')"), {"tabla": tabla})
        if not nombre:
            raise RuntimeError("La tabla " + tabla + " no tiene secuencia de ID.")
        # Los nombres proceden del catálogo de PostgreSQL, no de entradas del usuario.
        quote = db.bind.dialect.identifier_preparer.quote
        identificador = ".".join(quote(parte) for parte in nombre.split("."))
        ultimo = db.scalar(text("SELECT last_value FROM " + identificador))
        maximo = db.scalar(text("SELECT max(id) FROM " + tabla))
        if maximo is not None:
            db.execute(text("SELECT setval(CAST(:nombre AS regclass), :valor, true)"),
                       {"nombre": nombre, "valor": max(ultimo, maximo)})

    # Antes de insertar, comprueba que los IDs reservados pertenecen al fixture.
    for fila in ESTANCIAS:
        existente = db.execute(text("SELECT nombre FROM estancia WHERE id=:id"), fila).mappings().first()
        if existente and existente["nombre"] != fila["nombre"]:
            raise RuntimeError("El ID de estancia " + str(fila["id"]) + " ya pertenece a otro registro.")
    for fila in USUARIOS:
        existentes = db.execute(text(
            "SELECT id, correo FROM usuario WHERE id=:id OR lower(correo)=:correo"
        ), fila).mappings().all()
        if any(r["id"] != fila["id"] or r["correo"] != fila["correo"] for r in existentes):
            raise RuntimeError("Conflicto de ID/correo para la cuenta de prueba " + str(fila["id"]) + ".")

    for tabla in TABLAS:
        secuencia(tabla)

    for fila in ESTANCIAS:
        resultado = db.execute(text("""
            INSERT INTO estancia
                (id, nombre, latitud, longitud, calle, numero_exterior, colonia,
                 codigo_postal, ciudad, municipio, estado, activo)
            VALUES
                (:id, :nombre, :latitud, :longitud, 'Prueba', :numero, 'Pruebas',
                 '64000', 'Monterrey', 'Monterrey', 'Nuevo León', true)
            ON CONFLICT (id) DO NOTHING RETURNING id
        """), {**fila, "numero": str(fila["id"] * 100)})
        creados["estancia"] += int(resultado.scalar() is not None)

    for tabla, nombres in CATALOGOS.items():
        for nombre in nombres:
            resultado = db.execute(text(
                "INSERT INTO " + tabla + " (nombre) VALUES (:nombre) "
                "ON CONFLICT (nombre) DO NOTHING RETURNING id"
            ), {"nombre": nombre})
            creados[tabla] += int(resultado.scalar() is not None)

    for clave, descripcion in PERMISOS:
        resultado = db.execute(text("""
            INSERT INTO permiso (clave, descripcion) VALUES (:clave, :descripcion)
            ON CONFLICT (clave) DO NOTHING RETURNING id
        """), {"clave": clave, "descripcion": descripcion})
        creados["permiso"] += int(resultado.scalar() is not None)

    for fila in USUARIOS:
        if db.scalar(text("SELECT id FROM usuario WHERE id=:id"), fila) is not None:
            continue
        # Cada cuenta recibe su propio hash Argon2 con sal independiente.
        db.execute(text("""
            INSERT INTO usuario
                (id, nombre, apellido, correo, password, rol, estatus, estancia_id,
                 tipo_personal_id, sala_id, turno_template_id, intentos_fallidos,
                 bloqueado_hasta, ultimo_fallo_en)
            VALUES
                (:id, :nombre, :apellido, :correo, :password, :rol, :estatus,
                 :estancia_id, NULL, NULL, NULL, 0, NULL, NULL)
        """), {**fila, "password": hasher.hash(password)})
        creados["usuario"] += 1

    for tabla in TABLAS:
        secuencia(tabla)
    return creados


def run_seed(password):
    try:
        from sqlalchemy.exc import SQLAlchemyError
        from app.db.session import SessionLocal
    except Exception:
        print("No se pudo cargar el backend. Usa su entorno Python y configura POSTGRES_HOST, "
              "POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER y POSTGRES_PASSWORD.", file=sys.stderr)
        return 1

    try:
        # Una sola transacción: ante un conflicto no queda una carga parcial.
        with SessionLocal() as db:
            with db.begin():
                creados = poblar(db, password)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("No se pudo cargar la base. Verifica conexión, permisos y migraciones "
              "(alembic upgrade head). No se confirmó ningún registro.", file=sys.stderr)
        return 1
    except Exception:
        print("Falló la carga; se revirtieron los registros de esta ejecución.", file=sys.stderr)
        return 1
    for tabla, cantidad in creados.items():
        print(tabla + ": " + str(cantidad) + " registros nuevos")
    print("Carga completada. Los registros existentes y sus contraseñas se conservaron.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Usar PostgreSQL desde el entorno local.")
    parser.add_argument("--container", default="staffnest-api", help="Contenedor del backend.")
    args = parser.parse_args()
    raiz = Path(__file__).resolve().parents[1]
    usar_docker = False
    if not args.local and shutil.which("docker"):
        resultado = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Running}}", args.container],
            capture_output=True, text=True, timeout=15,
        )
        usar_docker = resultado.returncode == 0 and resultado.stdout.strip() == "true"
    if usar_docker:
        print("Destino: base configurada en el contenedor " + args.container)
    else:
        cargar_entorno_local(raiz)
        print("Destino local: " + os.getenv("POSTGRES_HOST", "(sin configurar)") +
              "/" + os.getenv("POSTGRES_DB", "(sin configurar)"))
    password = getpass.getpass("Contraseña común para las cuentas NUEVAS de prueba: ")
    if not password or len(password) > 1024:
        print("La contraseña debe tener entre 1 y 1024 caracteres.", file=sys.stderr)
        return 1
    if getpass.getpass("Repite la contraseña: ") != password:
        print("Las contraseñas no coinciden.", file=sys.stderr)
        return 1
    if not usar_docker:
        return run_seed(password)

    # Código y contraseña viajan por stdin, nunca como argumentos de proceso.
    bootstrap = (
        "import json,sys; p=json.load(sys.stdin); n={'__name__':'seed_worker'}; "
        "exec(compile(p['source'],'initial_test_seed.py','exec'),n); "
        "sys.exit(n['run_seed'](p['password']))"
    )
    resultado = subprocess.run(
        ["docker", "exec", "-i", args.container, "python", "-c", bootstrap],
        input=json.dumps({"source": Path(__file__).read_text(encoding="utf-8"), "password": password}),
        text=True,
    )
    return resultado.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nCarga cancelada.", file=sys.stderr)
        sys.exit(1)
    except (OSError, subprocess.TimeoutExpired):
        print("No se pudo acceder al proceso del backend.", file=sys.stderr)
        sys.exit(1)

