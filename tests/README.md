# Datos iniciales de prueba

Con el backend de Docker en ejecución y las migraciones aplicadas:

```bash
cd tests
python initial_test_seed.py
```

Detecta el contenedor `staffnest-api` y usa su conexión a PostgreSQL. Solo necesitas Python y acceso a Docker en tu equipo; las dependencias del backend se usan dentro del contenedor. No llama endpoints HTTP.

Solicita y confirma una contraseña común para las cuentas **nuevas**. Cada contraseña se guarda con Argon2. Las cuentas existentes conservan su contraseña.

## Datos incluidos

| Tabla | Datos |
|---|---|
| `usuario` | Los 11 usuarios documentados, con IDs 1–11, roles y estados de prueba. |
| `estancia` | Estancia Prueba (1), Estancia Norte (4) y Estancia Sur (5), con dirección y coordenadas ficticias. |
| `tipo_personal` | Maestra, Cocina, Limpieza y Administración. |
| `tipo_solicitud` | Permiso, Vacaciones, Salida anticipada, Aclaración de retraso y Cambio de turno. |
| `tipo_incidente` | Falta de personal, Conducta del personal, Seguridad, Infraestructura y Otro. |
| `permiso` | Completa las 38 claves del documento de endpoints; conserva las que ya insertaron las migraciones. |

Los usuarios no reciben sala, tipo de personal ni turno predeterminado: esos campos quedan en `NULL`. Presidencia también tiene `estancia_id = NULL`. El asistente no recibe concesiones automáticas en `usuario_permiso`.

Los datos están definidos al inicio de `initial_test_seed.py`. No crea salas, turnos, asistencias ni ausencias; por tanto, no sustituye los datos adicionales que requieren las pruebas de esos módulos.

## Repetir la carga

Solo inserta registros faltantes; no actualiza ni elimina registros existentes. Si un ID de usuario pertenece a otro correo, un correo tiene otro ID, o un ID de estancia tiene otro nombre, cancela la carga completa. Muestra cuántos registros nuevos insertó en cada tabla y ajusta las secuencias de IDs.

Las cuentas conservan sus estados documentados: no todas están habilitadas para iniciar sesión. La ejecución es transaccional; ante un error se revierten las inserciones.

## Backend sin Docker

Usa el entorno Python del backend con sus dependencias instaladas:

```bash
python initial_test_seed.py --local
```

Configura `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` y `POSTGRES_PASSWORD` en el entorno. También admite el archivo `.env` de la raíz o de `backend/` si está instalado `python-dotenv`; las variables ya exportadas tienen prioridad.

Para otro nombre de contenedor: `python initial_test_seed.py --container nombre`.

El script requiere el esquema actualizado mediante `alembic upgrade head`; no ejecuta migraciones.

## Demostración completa

`demo_seed.py` usa los modelos y la conexión del contenedor en ejecución. Primero
puedes inspeccionar los conteos exactos de todas las tablas de los esquemas de
usuario y los turnos/usuarios por estancia:

```bash
python tests/demo_seed.py --inspect
python tests/demo_seed.py --dry-run
python tests/demo_seed.py
```

Ejecuta estos comandos desde la raíz del repositorio. Se necesita acceso al socket
Docker. `--dry-run` revierte las filas insertadas; los valores de las secuencias de
PostgreSQL pueden avanzar incluso con rollback. La carga real confirma todas las
filas en una sola transacción. No ejecuta migraciones ni elimina datos.

Reutiliza las estancias activas existentes y completa hasta tres. Si hay cuatro,
prepara las cuatro; si hay más, se detiene para delimitar el alcance. Por estancia
incluye dos turnos demo (07–14 y 14–21), dos salas, un responsable, un asistente con
permisos, dos empleados, tres plantillas de tarea y conjuntos general/específico.
Añade tareas diarias y asistencias con tareas para anteayer, ayer, hoy y mañana,
con ejemplos de puntualidad, retraso, inasistencia y bitácoras de turnos terminados.
También incluye solicitudes pendientes/aprobadas/rechazadas, una ausencia futura
aprobada y dos incidentes (abierto/resuelto).

Las cuentas nuevas usan la contraseña solicitada y hashes Argon2 individuales:

- `demo.presidente@staffnest.test`
- `demo.responsable.<estancia_id>@staffnest.test`
- `demo.asistente.<estancia_id>@staffnest.test`
- `demo.empleado.<estancia_id>.1@staffnest.test`
- `demo.empleado.<estancia_id>.2@staffnest.test`

Conserva usuarios existentes y sus contraseñas. Repetir la carga el mismo día no
duplica los datos demo; en fechas posteriores añade los días que faltan. No cambia
estados ya existentes ni reinicia tareas completadas. Los conjuntos diarios
creados por el usuario se conservan sin agregarles tareas demo. Las solicitudes e
incidentes demo conservan sus fechas originales al repetir la carga.

El resultado JSON muestra conteos antes/después, filas añadidas, tablas vacías,
estancias y cuentas. `auditoria` registra las inserciones reales del script como
`staffnest-demo-seed`, sin contraseñas. `sesion` se deja al inicio de sesión real;
no se fabrican sesiones ni se altera `alembic_version`. Las direcciones y
coordenadas nuevas son ficticias; la validación geográfica de asistencia requiere
una ubicación compatible con la estancia.
