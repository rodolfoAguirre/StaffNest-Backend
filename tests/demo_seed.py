"""Inspect all application tables and add a small, repeatable demonstration dataset.

Run: python tests/demo_seed.py --inspect
     python tests/demo_seed.py             # asks for NEW demo accounts' password
     python tests/demo_seed.py --dry-run   # rolls back all inserted rows
Uses the running API container's models, dependencies, and database connection.
"""
import argparse
from datetime import UTC, datetime, time, timedelta
import getpass
import json
from pathlib import Path
import subprocess
import sys
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Monterrey")


def worker(options, password, catalogs, permissions):
    from sqlalchemy import func, inspect, select, text
    from app.db.session import SessionLocal
    from app.db.base import Base
    from app import models as m
    from app.password_utils import hasher

    now = datetime.now(UTC).replace(tzinfo=None)
    today = datetime.now(ZONE).date()
    report = {"date": str(today), "mode": options["mode"], "accounts": []}

    def counts(db):
        inspector = inspect(db.connection())
        quote = db.bind.dialect.identifier_preparer.quote_identifier
        result = {}
        for schema in inspector.get_schema_names():
            if schema == "information_schema" or schema.startswith("pg_"):
                continue
            for table in inspector.get_table_names(schema=schema):
                name = quote(schema) + "." + quote(table)
                result[schema + "." + table] = db.scalar(text("SELECT count(*) FROM " + name))
        return result

    with SessionLocal() as db:
        with db.begin():
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            if options["mode"] != "inspect":
                # Serialize seeds and prevent API writes racing the existence checks.
                names = sorted(Base.metadata.tables)
                quote = db.bind.dialect.identifier_preparer.quote_identifier
                db.execute(text("LOCK TABLE " + ", ".join(map(quote, names))
                                + " IN SHARE ROW EXCLUSIVE MODE"))
                # Existing fixtures use explicit IDs. Never move sequences backwards.
                for table in names:
                    if "id" not in Base.metadata.tables[table].c:
                        continue
                    sequence = db.scalar(text("SELECT pg_get_serial_sequence(:t, 'id')"), {"t": table})
                    if sequence:
                        maximum = db.scalar(text("SELECT max(id) FROM " + quote(table)))
                        current = db.scalar(text("SELECT last_value FROM " + ".".join(map(quote, sequence.split(".")))))
                        if maximum is not None:
                            db.execute(text("SELECT setval(CAST(:s AS regclass), :n, true)"),
                                       {"s": sequence, "n": max(maximum, current)})
            report["before"] = counts(db)
            report["initially_empty_tables"] = [key for key, value in report["before"].items() if value == 0]
            if options["mode"] == "inspect":
                report["estancias"] = [{"id": e.id, "nombre": e.nombre, "activo": e.activo,
                    "turno_templates": db.scalar(select(func.count()).select_from(m.TurnoTemplate).where(m.TurnoTemplate.estancia_id == e.id)),
                    "usuarios": db.scalar(select(func.count()).select_from(m.Usuario).where(m.Usuario.estancia_id == e.id))}
                    for e in db.scalars(select(m.Estancia).order_by(m.Estancia.id))]
                return report

            def ensure(model, key, **values):
                row = db.scalar(select(model).filter_by(**key))
                if row is not None:
                    return row
                row = model(**key, **values)
                db.add(row)
                db.flush()
                # Record actual seed insertions, without password hashes or secrets.
                pk = {c.name: str(getattr(row, c.name)) for c in inspect(model).primary_key}
                db.add(m.Auditoria(actor_usuario_id=None,
                    actor_identificador="staffnest-demo-seed", operacion="insert",
                    tabla=model.__tablename__, clave_registro=pk, ocurrido_en=now,
                    valores_anteriores=None, valores_nuevos={"origen": "demo_seed", **pk},
                    request_id="demo-seed-" + str(today)))
                return row

            def uid(label):
                return uuid5(NAMESPACE_URL, "staffnest-demo/" + label)

            def account(email, role, estancia=None, sala=None, turno=None):
                existing = db.scalar(select(m.Usuario).where(m.Usuario.correo == email))
                if existing and (existing.rol != role or existing.estancia_id != estancia):
                    raise RuntimeError("Demo account belongs to a different role/estancia: " + email)
                row = existing or ensure(m.Usuario, {"correo": email}, nombre=role.capitalize(),
                    apellido="Demo", password=hasher.hash(password), rol=role,
                    estatus="activo", estancia_id=estancia, sala_id=sala,
                    turno_template_id=turno, tipo_personal_id=personal.id if estancia else None)
                report["accounts"].append({"correo": email, "rol": role,
                    "estancia_id": estancia, "new": existing is None})
                return row

            catalog_models = {"tipo_personal": m.TipoPersonal, "tipo_solicitud": m.TipoSolicitud,
                              "tipo_incidente": m.TipoIncidente}
            for table, values in catalogs.items():
                for name in values:
                    ensure(catalog_models[table], {"nombre": name})
            personal = db.scalar(select(m.TipoPersonal).where(m.TipoPersonal.nombre == "Maestra"))
            permiso_tipo = db.scalar(select(m.TipoSolicitud).where(m.TipoSolicitud.nombre == "Permiso"))
            incidente_tipo = db.scalar(select(m.TipoIncidente).where(m.TipoIncidente.nombre == "Infraestructura"))
            grants = [ensure(m.Permiso, {"clave": key}, descripcion=description)
                      for key, description in permissions]
            account("demo.presidente@staffnest.test", "presidente")
            estancias = list(db.scalars(select(m.Estancia).where(m.Estancia.activo.is_(True)).order_by(m.Estancia.id)))
            if len(estancias) > 4:
                raise RuntimeError("More than 4 active estancias exist; select the demo scope before seeding.")
            for index in range(len(estancias), 3):
                name = "Estancia Demo " + ("Centro", "Jardines", "Sol")[index]
                if db.scalar(select(m.Estancia).where(m.Estancia.nombre == name)):
                    raise RuntimeError("An inactive estancia already uses demo name: " + name)
                estancias.append(ensure(m.Estancia, {"nombre": name}, latitud=25.67 + index * .02,
                    longitud=-100.31, calle="Calle de demostración", numero_exterior=str(100 + index),
                    colonia="Centro", codigo_postal="64000", ciudad="Monterrey", municipio="Monterrey",
                    estado="Nuevo León", activo=True))
            report["estancias"] = [{"id": e.id, "nombre": e.nombre} for e in estancias]
            for e in estancias:
                rooms = [ensure(m.Sala, {"estancia_id": e.id, "nombre": name}, min_personal_requerido=1)
                         for name in ("Demo Lactantes", "Demo Preescolar")]
                shifts = [ensure(m.TurnoTemplate, {"estancia_id": e.id, "nombre": name},
                    hora_inicio=time(start), hora_fin=time(end), tolerancia_inicio=10, tolerancia_fin=5)
                    for name, start, end in (("Demo Matutino", 7, 14), ("Demo Vespertino", 14, 21))]
                boss = account(f"demo.responsable.{e.id}@staffnest.test", "responsable", e.id)
                assistant = account(f"demo.asistente.{e.id}@staffnest.test", "asistente", e.id)
                for grant in grants:
                    ensure(m.UsuarioPermiso, {"usuario_id": assistant.id, "permiso_id": grant.id})
                staff = [account(f"demo.empleado.{e.id}.{i+1}@staffnest.test", "empleado", e.id,
                                 rooms[i].id, shifts[i].id) for i in range(2)]
                templates = [ensure(m.TaskTemplate, {"nombre": f"Demo {e.id}: {name}"}, estancia_id=e.id,
                    descripcion=description) for name, description in (
                        ("Preparar sala", "Revisar limpieza y materiales antes de recibir al grupo."),
                        ("Actividad educativa", "Realizar una actividad de lectura y juego."),
                        ("Entregar relevo", "Registrar novedades y entregar materiales al siguiente turno."))]
                sets = [ensure(m.TaskSetTemplate, {"estancia_id": e.id, "nombre": "Demo " + kind},
                        tipo=kind, descripcion="Rutina de demostración") for kind in ("general", "especifico")]
                for task_set in sets:
                    for order, template in enumerate(templates, 1):
                        ensure(m.TaskSetTemplateTaskTemplate,
                            {"task_set_template_id": task_set.id, "task_template_id": template.id}, orden=order)

                def tasks(parent, parent_id, completed=False, room=None, started=False):
                    for order, template in enumerate(templates, 1):
                        ensure(m.Task, {parent: parent_id, "task_template_id": template.id},
                            nombre=template.nombre, descripcion=template.descripcion, orden=order,
                            sala_id=room, completado=completed or (started and order == 1))

                for delta in (-2, -1, 0, 1):
                    day = today + timedelta(days=delta)
                    daily = db.scalar(select(m.DailyTaskSet).filter_by(estancia_id=e.id, fecha=day))
                    # Do not attach demo tasks to an existing user-created daily set.
                    if daily is None:
                        daily = ensure(m.DailyTaskSet, {"estancia_id": e.id, "fecha": day},
                            task_set_template_id=sets[0].id, titulo="Demo: rutina diaria", texto="Actividades del equipo")
                    if daily.titulo == "Demo: rutina diaria" and daily.task_set_template_id == sets[0].id:
                        tasks("daily_task_set_id", daily.id, delta < 0, started=delta == 0)
                    for i, employee in enumerate(staff):
                        shift = shifts[i]
                        start = datetime.combine(day, shift.hora_inicio, ZONE).astimezone(UTC).replace(tzinfo=None)
                        end = datetime.combine(day, shift.hora_fin, ZONE).astimezone(UTC).replace(tzinfo=None)
                        if end <= start:
                            end += timedelta(days=1)
                        absent = delta == -2 and i == 1
                        entered = start + timedelta(minutes=18 if i else 0)
                        entered = entered if entered <= now and not absent else None
                        status = "ausente" if absent else (("entrada_tardia" if i else "a_tiempo") if entered else None)
                        attendance = ensure(m.Asistencia, {"usuario_id": employee.id, "inicio_programado": start},
                            estancia_id=e.id, turno_template_id=shift.id, nombre_turno=shift.nombre,
                            fin_programado=end, tolerancia_inicio=shift.tolerancia_inicio,
                            tolerancia_fin=shift.tolerancia_fin, task_set_template_id=sets[1].id,
                            entrada=entered, salida=end if entered and end <= now else None,
                            estatus_entrada=status, observaciones="Demostración StaffNest")
                        tasks("asistencia_id", attendance.id, attendance.salida is not None, rooms[i].id,
                              started=attendance.entrada is not None)
                        if attendance.salida:
                            ensure(m.Bitacora, {"asistencia_id": attendance.id},
                                id=uid(f"bitacora/{attendance.id}"), estancia_id=e.id,
                                creado_por_id=employee.id, titulo="Demo: cierre de turno",
                                contenido="Actividades realizadas. Material listo para el siguiente turno.",
                                creado_en=attendance.salida)
                for i, status in enumerate(("pendiente", "aprobada", "rechazada")):
                    day = today + timedelta(days=7 + i)
                    request = ensure(m.Solicitud, {"id": uid(f"solicitud/{e.id}/{status}")},
                        usuario_id=staff[0].id, tipo_solicitud_id=permiso_tipo.id, estatus=status,
                        motivo="Demo: permiso por trámite personal",
                        detalles={"version": 1, "fecha_inicio": str(day), "fecha_fin": str(day)},
                        creada_en=now - timedelta(days=1),
                        resuelta_por_id=boss.id if i else None, resuelta_en=now if i else None,
                        comentario_resolucion="Resolución de demostración" if i else None)
                    if status == "aprobada":
                        ensure(m.Ausencia, {"solicitud_id": request.id}, usuario_id=staff[0].id,
                            tipo="permiso", fecha_inicio=datetime.fromisoformat(request.detalles["fecha_inicio"]).date(),
                            fecha_fin=datetime.fromisoformat(request.detalles["fecha_fin"]).date())
                for status in ("abierto", "resuelto"):
                    ensure(m.Incidente, {"id": uid(f"incidente/{e.id}/{status}")}, estancia_id=e.id,
                        reportado_por_id=staff[0].id, tipo_incidente_id=incidente_tipo.id,
                        estatus=status, titulo="Demo: revisión de mobiliario", descripcion="Revisar una silla de la sala.",
                        creado_en=now - timedelta(days=1), sala_id=rooms[0].id,
                        resuelto_por_id=boss.id if status == "resuelto" else None,
                        resuelto_en=now if status == "resuelto" else None,
                        resolucion="Mobiliario revisado y reparado." if status == "resuelto" else None)
            db.flush()
            report["after"] = counts(db)
            report["added"] = {key: value - report["before"][key] for key, value in report["after"].items()}
            report["empty_tables"] = [key for key, value in report["after"].items() if value == 0]
            if options["mode"] == "dry-run":
                db.rollback()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--inspect", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    parser.add_argument("--container", default="staffnest-api")
    args = parser.parse_args()
    mode = "inspect" if args.inspect else "dry-run" if args.dry_run else "seed"
    subprocess.run(["docker", "inspect", "--format", "{{.State.Running}}", args.container],
                   check=True, stdout=subprocess.DEVNULL)
    password = ""
    if mode != "inspect":
        password = getpass.getpass("Password for NEW demo accounts: ")
        if not password or len(password) > 1024 or getpass.getpass("Repeat password: ") != password:
            raise RuntimeError("Passwords must match and contain 1–1024 characters.")
    from initial_test_seed import CATALOGOS, PERMISOS
    bootstrap = (
        "import json,sys; p=json.load(sys.stdin); n={'__name__':'demo_worker'}; "
        "exec(compile(p.pop('source'),'demo_seed.py','exec'),n); "
        "print(json.dumps(n['worker'](**p),ensure_ascii=False,indent=2))"
    )
    payload = {"source": Path(__file__).read_text(), "options": {"mode": mode},
               "password": password, "catalogs": CATALOGOS, "permissions": PERMISOS}
    # Secrets travel over stdin and are never embedded in command arguments.
    return subprocess.run(["docker", "exec", "-i", args.container, "python", "-c", bootstrap],
                          input=json.dumps(payload), text=True).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt) as exc:
        print("Demo seed stopped: " + str(exc), file=sys.stderr)
        sys.exit(1)
