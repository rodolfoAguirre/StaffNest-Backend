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
| `permiso` | Completa las 37 claves del documento de endpoints; conserva las que ya insertaron las migraciones. |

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
