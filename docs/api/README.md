# Guía de consumo de la API para frontend

Esta guía describe los endpoints registrados en StaffNest API `0.1.0` y su comportamiento según el código del repositorio. Los correos, identificadores y fechas de los ejemplos son ilustrativos. Sustituye esos valores por datos del entorno con el que trabajes.

Consulta la [lista de endpoints y permisos](lista-de-endpoints-y-permisos.md) para ver el alcance por rol y el estado de implementación documentado.

## Índice

- [Conexión y preparación del entorno](#conexión-y-preparación-del-entorno)
- [Convenciones HTTP](#convenciones-http)
- [Autenticación y ciclo de sesión](#autenticación-y-ciclo-de-sesión)
- [Roles y alcance de acceso](#roles-y-alcance-de-acceso)
- [Modelos de respuesta](#modelos-de-respuesta)
- [Resumen de endpoints](#resumen-de-endpoints)
- [Comprobaciones públicas](#comprobaciones-públicas)
- [Sesiones](#sesiones)
- [Usuarios](#usuarios)
- [Permisos](#permisos)
- [Errores y tratamiento en la interfaz](#errores-y-tratamiento-en-la-interfaz)
- [Ejemplo de cliente JavaScript](#ejemplo-de-cliente-javascript)
- [Flujos de integración](#flujos-de-integración)
- [Documentación interactiva y fuentes](#documentación-interactiva-y-fuentes)

## Conexión y preparación del entorno

La URL base local es `http://127.0.0.1:8000`. Las rutas de acceso usan `/api/v1`. `/health` está directamente en la raíz. Utiliza las rutas indicadas en esta guía sin añadir una barra final.

Para poner en marcha el backend, consulta la [guía general del repositorio](../../README.md#docker-y-docker-compose). Los endpoints de sesiones, usuarios y permisos necesitan PostgreSQL accesible y las migraciones aplicadas con `alembic upgrade head`.

El equipo de backend debe preparar lo siguiente para el entorno de integración:

- Una cuenta existente y su contraseña, guardada en el backend como hash Argon2. El repositorio carece de un script de carga inicial de cuentas y del catálogo de permisos.
- Las estancias y los registros relacionados que se utilizarán en los formularios de asignación.
- La variable privada `JWT_SECRET` con al menos 32 caracteres. Compose ya la transmite al servicio `api`, pero `.env.example` solo declara `POSTGRES_PASSWORD`. Agrega `JWT_SECRET` a la configuración privada del backend y recrea `api` con `docker compose up -d api` si modificas ese valor.

`JWT_SECRET` pertenece exclusivamente al servidor. El frontend recibe el token generado durante el inicio de sesión.

### Navegador y CORS

La aplicación actual está creada sin `CORSMiddleware`. Un frontend servido desde otro puerto u host, como `http://localhost:5173`, tiene un origen distinto a `http://127.0.0.1:8000`. Para desarrollar en el navegador, configura el proxy del servidor de desarrollo del frontend para reenviar `/api/v1` y `/health` a `http://127.0.0.1:8000`. Consume entonces rutas relativas desde el frontend.

Para acceso directo entre orígenes, el backend debe habilitar explícitamente el origen, los métodos y los encabezados necesarios, incluido `Authorization`. El modo `no-cors` de `fetch` impide leer las respuestas y enviar correctamente estas solicitudes autenticadas. Una prueba exitosa en Postman o `curl` comprueba HTTP, mientras que la integración en navegador también requiere resolver CORS o usar el proxy.

## Convenciones HTTP

| Aspecto | Contrato |
| --- | --- |
| Solicitudes con cuerpo | JSON con `Content-Type: application/json`. |
| Respuestas con datos | JSON. Los recursos de documentación también sirven HTML. |
| Autenticación | Encabezado `Authorization: Bearer <access_token>`. |
| GET y operaciones de permisos | Se envían sin cuerpo. |
| Respuestas `204` | Cuerpo vacío. El cliente debe comprobar el estado antes de llamar a `response.json()`. |
| Identificadores en rutas | `usuario_id` es un entero. La existencia y el alcance se comprueban en el servidor. |
| Valores nulos | Se representan con `null`. En los formularios PATCH, omitir un campo conserva su valor y enviar `null` lo elimina cuando ese campo lo admite. |
| Fechas de sesión | Cadenas ISO 8601 en UTC, por ejemplo `2026-11-22T20:00:00Z`. |
| Listados | Arreglos JSON directos, incluido `[]` cuando el resultado está vacío. |

Los cuerpos de alta, edición, baja, traslado y cambio de turno rechazan campos adicionales con `422`. El modelo de inicio de sesión ignora campos adicionales, por lo que el cliente debe enviar únicamente `correo` y `password`.

## Autenticación y ciclo de sesión

1. Envía el correo y la contraseña a `POST /api/v1/sesiones`.
2. Conserva `access_token` y `expires_at` de la respuesta `201`.
3. Envía el token como Bearer en cada solicitud protegida.
4. Consulta `GET /api/v1/sesiones/actual` para obtener el perfil, rol y estancia actuales. Si el rol es `asistente`, consulta también sus concesiones en `GET /api/v1/usuarios/{id}/permisos`.
5. Al cerrar sesión, llama a `DELETE /api/v1/sesiones/actual` y elimina el token del estado del frontend.

El token dura **12 horas** desde su emisión. El servidor firma el JWT y registra la sesión en PostgreSQL. Las rutas protegidas por usuario actual verifican tanto el token como la vigencia de la sesión, su revocación y el estatus de la cuenta. Para entrar y conservar acceso se admiten los estatus `activo` y `en_permiso`.

La API usa encabezados Bearer y devuelve el token en JSON. El flujo de autenticación actual requiere iniciar sesión otra vez al expirar el token. El frontend puede usar `expires_at` para anticipar la caducidad y debe atender cualquier `401`, que también puede indicar revocación o un cambio de estatus.

Los roles y las concesiones se consultan en la base de datos en cada operación. Una concesión añadida o retirada puede tener efecto con el mismo token. Después de cambiar permisos, vuelve a consultar las concesiones para actualizar la interfaz.

## Roles y alcance de acceso

| Operación | `presidente` | `responsable` | `asistente` | `empleado` |
| --- | --- | --- | --- | --- |
| Consultar la propia sesión y cerrarla | Sí | Sí | Sí | Sí |
| Consultar ausencias | Global | Usuarios de su estancia | Denegado | Solo propias |
| Editar nombre, apellido y correo propios | Sí | Sí | Sí | Sí |
| Listar y consultar usuarios | Todas las estancias | Su estancia | Denegado | Denegado |
| Crear empleados | Denegado | Su estancia | Su estancia, con `usuario.crear` | Denegado |
| Crear asistentes | Denegado | Su estancia | Denegado | Denegado |
| Reingresar personal transferido mediante alta | Denegado | Estancia destino | Denegado | Denegado |
| Editar personal | Denegado | Empleados y asistentes de su estancia | Empleados y asistentes de su estancia, con `usuario.modificar` | Denegado |
| Dar de baja y trasladar personal | Denegado | Empleados y asistentes de su estancia | Denegado | Denegado |
| Cambiar el turno propio con `/turno-default` | Denegado | Sí, sobre sí mismo | Denegado | Denegado |
| Consultar catálogo de permisos | Sí | Sí | Denegado | Denegado |
| Consultar concesiones de un asistente | Cualquier estancia | Su estancia | Solo las propias | Denegado |
| Conceder o retirar permisos | Denegado | Asistentes de su estancia | Denegado | Denegado |

Las operaciones que requieren una estancia asignada devuelven `403` si falta esa asignación. El rol `presidente` tiene el alcance de lectura indicado en la tabla. Cada operación de escritura aplica sus propias reglas.

`usuario.crear` es la clave que el código comprueba para permitir que un asistente cree empleados. La concesión cubre esa operación específica. Obtén las claves disponibles desde el catálogo de permisos, cuyo contenido depende de los datos cargados en el entorno.

## Modelos de respuesta

### UsuarioLectura

Usado por el listado, detalle, edición y cambio de turno. También aparece dentro de `AltaRespuesta`.

```json
{
  "id": 42,
  "nombre": "Ana",
  "apellido": "López",
  "correo": "ana@example.com",
  "rol": "empleado",
  "estatus": "activo",
  "estancia_id": 4,
  "sala_id": null,
  "tipo_personal_id": null,
  "turno_template_id": null
}
```

| Campo | Tipo | Significado |
| --- | --- | --- |
| `id` | Entero | Identificador del usuario. |
| `nombre`, `apellido`, `correo` | Cadena | Datos de identificación. |
| `rol` | Cadena enumerada | `presidente`, `responsable`, `asistente` o `empleado`. |
| `estatus` | Cadena enumerada | `activo`, `baja`, `transferido`, `en_vacaciones` o `en_permiso`. |
| `estancia_id` | Entero o `null` | Estancia asignada. |
| `sala_id` | Entero o `null` | Sala asignada. |
| `tipo_personal_id` | Entero o `null` | Tipo de personal asignado. |
| `turno_template_id` | Entero o `null` | Turno predeterminado asignado. |

Todos los campos del objeto aparecen en la respuesta, incluidos los que valen `null`. Las respuestas de lectura omiten la contraseña, su hash y los contadores internos de seguridad.

### UsuarioSesion

Contiene los campos `id`, `nombre`, `apellido`, `correo`, `rol`, `estatus` y `estancia_id`. Los datos de sala, tipo de personal y turno se obtienen mediante las rutas de usuarios cuando el rol tiene autorización para consultarlas.

```json
{
  "id": 3,
  "nombre": "Laura",
  "apellido": "Pérez",
  "correo": "laura@example.com",
  "rol": "responsable",
  "estatus": "activo",
  "estancia_id": 4
}
```

### PermisoLectura

Cada elemento del catálogo y de las concesiones contiene `clave` y `descripcion`, ambas cadenas. La siguiente clave tiene un uso explícito en la autorización del alta. Su presencia en el catálogo requiere que el entorno la tenga registrada.

```json
{
  "clave": "usuario.crear",
  "descripcion": "Crear empleados"
}
```

## Resumen de endpoints

Para el inventario completo y su estado de avance, consulta la [lista de endpoints y permisos](lista-de-endpoints-y-permisos.md#avance-por-endpoint).

| Método | Ruta | Acceso | Respuesta exitosa |
| --- | --- | --- | --- |
| GET | `/health` | Público | `200`, estado de la API. |
| GET | `/api/v1/ping` | Público | `200`, mensaje de prueba. |
| POST | `/api/v1/sesiones` | Público, con credenciales | `201`, token. |
| GET | `/api/v1/sesiones/actual` | Bearer | `200`, `UsuarioSesion`. |
| DELETE | `/api/v1/sesiones/actual` | Bearer | `204`. |
| GET | `/api/v1/usuarios` | Presidente o responsable | `200`, `UsuarioLectura[]`. |
| GET | `/api/v1/usuarios/{usuario_id}` | Presidente o responsable | `200`, `UsuarioLectura`. |
| POST | `/api/v1/usuarios` | Responsable o asistente autorizado | `201` en alta, `200` en reingreso, `AltaRespuesta`. |
| PATCH | `/api/v1/usuarios/me` | Cualquier rol, sobre sí mismo | `200`, `UsuarioLectura`. |
| PATCH | `/api/v1/usuarios/{usuario_id}` | Responsable o asistente con `usuario.modificar` | `200`, `UsuarioLectura`. |
| PATCH | `/api/v1/usuarios/{usuario_id}/turno-default` | Responsable sobre sí mismo | `200`, `UsuarioLectura`. |
| POST | `/api/v1/usuarios/{usuario_id}/baja` | Responsable | `204`. |
| POST | `/api/v1/usuarios/{usuario_id}/traslado` | Responsable | `204`. |
| GET | `/api/v1/permisos` | Presidente o responsable | `200`, `PermisoLectura[]`. |
| GET | `/api/v1/usuarios/{usuario_id}/permisos` | Según rol y estancia | `200`, `PermisoLectura[]`. |
| PUT | `/api/v1/usuarios/{usuario_id}/permisos/{clave}` | Responsable | `204`. |
| DELETE | `/api/v1/usuarios/{usuario_id}/permisos/{clave}` | Responsable | `204`. |

Los errores comunes se describen en [Errores y tratamiento en la interfaz](#errores-y-tratamiento-en-la-interfaz). Todas las rutas protegidas pueden devolver `401`. Los parámetros o cuerpos inválidos pueden producir `422`. Cada apartado detalla las reglas y errores propios de su operación.

## Comprobaciones públicas

### GET /health

Solicitud sin autenticación, parámetros ni cuerpo. Comprueba que la aplicación responde por HTTP. La conexión y el esquema de PostgreSQL requieren una comprobación independiente.

```http
GET /health HTTP/1.1
Host: 127.0.0.1:8000
```

Respuesta `200 OK`:

```json
{"status": "ok"}
```

### GET /api/v1/ping

Solicitud sin autenticación, parámetros ni cuerpo.

```http
GET /api/v1/ping HTTP/1.1
Host: 127.0.0.1:8000
```

Respuesta `200 OK`:

```json
{"message": "pong"}
```

## Sesiones

### POST /api/v1/sesiones

Inicia una sesión con una cuenta existente. La solicitud usa JSON y se envía sin Bearer.

| Campo | Obligatorio | Validación |
| --- | --- | --- |
| `correo` | Sí | Cadena de 1 a 254 caracteres. Se recortan los espacios exteriores y se convierte a minúsculas antes de buscar la cuenta. |
| `password` | Sí | Cadena de 1 a 1024 caracteres. Se valida contra el hash Argon2. |

```http
POST /api/v1/sesiones HTTP/1.1
Host: 127.0.0.1:8000
Content-Type: application/json

{
  "correo": "laura@example.com",
  "password": "CONTRASENA_DE_LA_CUENTA"
}
```

Respuesta `201 Created`, con el encabezado `Cache-Control: no-store`:

```json
{
  "access_token": "JWT_DEVUELTO_POR_EL_SERVIDOR",
  "token_type": "bearer",
  "expires_at": "2026-11-22T20:00:00Z"
}
```

El texto de ejemplo del token es un marcador. Debes usar el `access_token` recibido del servidor.

| Código | Situación |
| --- | --- |
| `401` | Credenciales incorrectas, cuenta inexistente, cuenta bloqueada o estatus distinto de `activo` y `en_permiso`. El mensaje es `Credenciales inválidas` en todos estos casos. |
| `422` | Cuerpo inválido. La respuesta es `{"detail":"Datos de sesión inválidos"}`. |
| `503` | El servidor está ocupado verificando contraseñas. Devuelve `Retry-After: 5`. |

Cinco fallos de contraseña de una cuenta válida pueden bloquearla durante **15 minutos**. El contador se reinicia cuando han pasado más de 15 minutos desde el último fallo. Un inicio de sesión correcto reinicia los contadores. La respuesta de bloqueo también es `401`, por lo que el frontend debe evitar reintentos automáticos de credenciales.

### GET /api/v1/sesiones/actual

Obtiene el usuario de la sesión autenticada. Se envía sin parámetros ni cuerpo.

```http
GET /api/v1/sesiones/actual HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Devuelve `200 OK` con el objeto [UsuarioSesion](#usuariosesion). Devuelve `401` si el token, la sesión o el estatus actual impiden el acceso. El objeto permite decidir qué pantallas mostrar según el rol y la estancia.

### DELETE /api/v1/sesiones/actual

Revoca la sesión asociada al token enviado. Se envía sin parámetros ni cuerpo.

```http
DELETE /api/v1/sesiones/actual HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Devuelve `204 No Content`, con cuerpo vacío. Las demás sesiones de la cuenta conservan su estado.

Esta ruta valida la firma y las fechas del JWT para identificar la sesión que se debe revocar. Si repites el cierre con el mismo token mientras el JWT siga siendo válido, devuelve `204` aunque la sesión ya estuviera revocada. Un token ausente, inválido o expirado produce `401`.

## Usuarios

### GET /api/v1/usuarios

Lista los usuarios visibles para el actor autenticado. Un presidente consulta todas las estancias. Un responsable consulta únicamente su estancia y debe tenerla asignada. Otros roles reciben `403`.

| Parámetro de consulta | Tipo | Predeterminado | Restricción |
| --- | --- | --- | --- |
| `limite` | Entero | `50` | Entre `1` y `100`. |
| `offset` | Entero | `0` | Mayor o igual que `0`. |

```http
GET /api/v1/usuarios?limite=50&offset=0 HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Respuesta `200 OK`:

```json
[
  {
    "id": 42,
    "nombre": "Ana",
    "apellido": "López",
    "correo": "ana@example.com",
    "rol": "empleado",
    "estatus": "activo",
    "estancia_id": 4,
    "sala_id": null,
    "tipo_personal_id": null,
    "turno_template_id": null
  }
]
```

La lista se ordena por `id` ascendente e incluye todos los roles y estatus dentro del alcance autorizado, incluidos `baja` y `transferido`. La respuesta solo contiene el arreglo de usuarios. Para paginar, incrementa `offset` en `limite` y termina cuando una página tenga menos elementos que el límite. Los filtros disponibles en esta ruta son `limite` y `offset`.

Errores propios de la operación: `403` por rol o falta de estancia, `422` por parámetros inválidos.

### GET /api/v1/usuarios/{usuario_id}

Consulta un usuario por su identificador entero, sin cuerpo ni parámetros de consulta. Aplica el mismo alcance de lectura del listado.

```http
GET /api/v1/usuarios/42 HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Devuelve `200 OK` con [UsuarioLectura](#usuariolectura). Los errores propios son `403` por falta de autorización y `404` con `Usuario no encontrado` si el usuario está fuera de la estancia del responsable o si el identificador no existe.

### POST /api/v1/usuarios

Da de alta personal en la estancia del actor autenticado. Un responsable puede crear `empleado` o `asistente`. Un asistente con el permiso `usuario.crear` puede crear `empleado`. El actor necesita una estancia asignada.

| Campo | Obligatorio | Validación |
| --- | --- | --- |
| `nombre` | Sí | Cadena de 1 a 150 caracteres después de recortar espacios exteriores. |
| `apellido` | Sí | Cadena de 1 a 150 caracteres después de recortar espacios exteriores. |
| `correo` | Sí | Hasta 254 caracteres, con el patrón `^[^\s@]+@[^\s@]+\.[^\s@]+$`. Se recortan espacios exteriores y se guarda en minúsculas. |
| `rol` | Sí | `empleado` o `asistente`. |

```http
POST /api/v1/usuarios HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "nombre": "Ana",
  "apellido": "López",
  "correo": "ana@example.com",
  "rol": "empleado"
}
```

El servidor asigna `estancia_id` a partir del actor, genera una contraseña inicial y establece el estatus `activo`. El cuerpo admite los cuatro campos de la tabla.

Respuesta `201 Created` para un usuario nuevo, con `Cache-Control: no-store`:

```json
{
  "usuario": {
    "id": 42,
    "nombre": "Ana",
    "apellido": "López",
    "correo": "ana@example.com",
    "rol": "empleado",
    "estatus": "activo",
    "estancia_id": 4,
    "sala_id": null,
    "tipo_personal_id": null,
    "turno_template_id": null
  },
  "password_inicial": "CONTRASENA_GENERADA_POR_EL_SERVIDOR"
}
```

`AltaRespuesta` contiene `usuario` de tipo `UsuarioLectura` y `password_inicial` de tipo cadena. Muestra la contraseña solo en el resultado de la operación y evita registrarla en logs o analítica. Las consultas posteriores del usuario omiten este campo. La cuenta creada puede iniciar sesión con esa contraseña. El cambio y la recuperación de contraseña requieren endpoints futuros.

**Reingreso de un usuario transferido.** La misma ruta devuelve `200 OK` y el mismo formato `AltaRespuesta` si un responsable de la estancia destino envía un correo ya existente, cuyo usuario tiene estatus `transferido`, pertenece a esa estancia y conserva el rol enviado. Mantiene el `id`, actualiza nombre y apellido, genera otra contraseña, activa la cuenta y retira sesiones y concesiones anteriores. Esta excepción se aplica a responsables.

| Código | Situación |
| --- | --- |
| `403` | Actor sin estancia, rol no autorizado o asistente sin `usuario.crear` intentando el alta. También ocurre si un asistente intenta crear otro asistente. |
| `409` | `El correo ya está registrado`. El correo es único en toda la base y el registro existente no cumple las condiciones de reingreso. |
| `422` | Campos faltantes, adicionales o inválidos. |
| `503` | Saturación del cálculo de contraseñas. Devuelve `Retry-After: 5`. |

### PATCH /api/v1/usuarios/me

Edita el perfil del usuario identificado por la sesión. Disponible para empleado, asistente, responsable y presidente con sesión válida, incluso sin estancia asignada. No requiere permisos delegados.

| Campo | Puede omitirse | Puede ser `null` | Validación |
| --- | --- | --- | --- |
| `nombre` | Sí | No | De 1 a 150 caracteres después de recortar espacios exteriores. |
| `apellido` | Sí | No | De 1 a 150 caracteres después de recortar espacios exteriores. |
| `correo` | Sí | No | Máximo 254 caracteres y el mismo patrón de formato que en el alta. Se recortan espacios y se convierte a minúsculas. |

Debe enviarse al menos un campo. No admite campos adicionales, incluido `usuario_id`. El identificador del usuario se obtiene exclusivamente de la sesión.

Devuelve `200 OK` con `UsuarioLectura`; conservar los valores existentes también devuelve `200`. Un correo registrado por otra cuenta devuelve `409` con `El correo ya está registrado`, incluso ante una colisión concurrente. La petición se revierte completa si hay conflicto. Los datos inválidos devuelven `422` y una sesión inválida devuelve `401`.

El cambio de correo es inmediato, sin verificación adicional. Conserva las sesiones existentes; los siguientes inicios de sesión utilizan el correo nuevo. La auditoría guarda los valores anteriores y nuevos y el correo del actor anterior a la modificación.

### PATCH /api/v1/usuarios/{usuario_id}

R y A con `usuario.modificar` pueden editar empleados y asistentes de su estancia. Ambos roles tienen los mismos campos y validaciones. El estatus actual del destino no impide editarlo.

| Campo | Puede omitirse | Puede ser `null` | Validación |
| --- | --- | --- | --- |
| `nombre` | Sí | No | De 1 a 150 caracteres después de recortar espacios exteriores. |
| `apellido` | Sí | No | De 1 a 150 caracteres después de recortar espacios exteriores. |
| `tipo_personal_id` | Sí | Sí | Entero positivo que exista en el catálogo. |
| `estatus` | Sí | No | `activo`, `baja`, `transferido`, `en_vacaciones` o `en_permiso`. |
| `sala_id` | Sí | Sí | Entero positivo de una sala de la estancia del actor. |
| `turno_template_id` | Sí | Sí | Entero positivo de un turno de la estancia del actor. |

Debes enviar al menos un campo. Omite los campos que quieras conservar. Envía `null` en una asignación para retirarla. El modelo admite únicamente los seis campos de la tabla.

```http
PATCH /api/v1/usuarios/42 HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "nombre": "Ana María",
  "sala_id": null
}
```

Devuelve `200 OK` con [UsuarioLectura](#usuariolectura), reflejando los valores guardados. Por ejemplo, `nombre` será `Ana María` y `sala_id` será `null` para la solicitud anterior. Enviar valores iguales a los existentes también devuelve `200`.

| Código | Situación |
| --- | --- |
| `403` | Actor sin estancia, rol no autorizado o asistente sin `usuario.modificar`. |
| `404` | `Usuario no encontrado`. El destino no existe, está en otra estancia o su rol es distinto de `empleado` y `asistente`. |
| `422` | Cuerpo vacío, `nombre`, `apellido` o `estatus` con `null`, campos adicionales o asignaciones inválidas. |

Las asignaciones inválidas pueden devolver `Tipo de personal inválido`, `sala_id inválido para esta estancia` o `turno_template_id inválido para esta estancia`.

Cambiar `estatus` aquí actualiza directamente esa columna y registra auditoría. No ejecuta los flujos de baja, traslado o ausencia: no cambia la estancia, elimina programación, retira concesiones ni crea ausencias. La autenticación sigue comprobando el estatus actual en cada solicitud. El permiso `usuario.modificar` se incorpora al catálogo mediante una migración; el responsable debe concederlo explícitamente al asistente.

### PATCH /api/v1/usuarios/{usuario_id}/turno-default

Cambia el turno predeterminado del propio responsable. `usuario_id` debe coincidir con el `id` obtenido en la sesión actual. El actor debe tener estancia asignada.

```http
PATCH /api/v1/usuarios/3/turno-default HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
Content-Type: application/json

{"turno_template_id": 8}
```

`turno_template_id` es obligatorio y admite un entero positivo correspondiente a un turno de la misma estancia, o `null` para retirar la asignación.

```json
{"turno_template_id": null}
```

Devuelve `200 OK` con [UsuarioLectura](#usuariolectura) del responsable y el `turno_template_id` actualizado. Devuelve `403` si el actor intenta editar otro usuario, carece de estancia o tiene otro rol. Devuelve `422` si falta el campo, hay campos adicionales o el turno es inválido para esa estancia.

### POST /api/v1/usuarios/{usuario_id}/baja

Da de baja a un empleado o asistente de la estancia del responsable. El usuario conserva su registro histórico y cambia a estatus `baja`.

| Campo | Obligatorio | Validación |
| --- | --- | --- |
| `causa` | Sí | Cadena de 1 a 250 caracteres después de recortar espacios exteriores. |
| `detalle` | No | Cadena de hasta 1000 caracteres o `null`. Se recortan espacios exteriores. |

```http
POST /api/v1/usuarios/42/baja HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "causa": "Fin de contrato",
  "detalle": "Baja solicitada por administración"
}
```

Devuelve `204 No Content`. Revoca las sesiones y retira las concesiones del usuario. También elimina sus asistencias futuras de la estancia actual que aún no tengan entrada ni salida y las tareas vinculadas a esas asistencias. La causa y el detalle se guardan en auditoría.

| Código | Situación |
| --- | --- |
| `403` | Actor sin estancia o con rol distinto de `responsable`. |
| `404` | Destino inexistente, de otra estancia o con otro rol distinto de `empleado` y `asistente`. |
| `409` | Destino ya de baja o transferido, asistencia en curso o una asistencia futura con bitácora. |
| `422` | Cuerpo inválido, incluida una causa vacía o campos adicionales. |

Después del éxito, vuelve a consultar el listado. La cuenta sigue visible con estatus `baja` dentro del alcance de lectura.

### POST /api/v1/usuarios/{usuario_id}/traslado

Traslada un empleado o asistente desde la estancia del responsable a otra estancia activa.

```http
POST /api/v1/usuarios/42/traslado HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
Content-Type: application/json

{"estancia_destino_id": 5}
```

`estancia_destino_id` es obligatorio, debe ser un entero positivo y debe identificar una estancia activa distinta de la actual.

Devuelve `204 No Content`. Cambia la estancia y el estatus a `transferido`, deja `sala_id` y `turno_template_id` en `null`, revoca las sesiones y elimina las concesiones. El campo `tipo_personal_id` conserva su valor. Retira la programación futura bajo las mismas reglas de la baja.

| Código | Situación |
| --- | --- |
| `403` | Actor sin estancia o con rol distinto de `responsable`. |
| `404` | Destino del movimiento inexistente, de otra estancia o con otro rol distinto de `empleado` y `asistente`. |
| `409` | Usuario ya de baja o transferido, asistencia en curso o asistencia futura con bitácora. |
| `422` | `La estancia destino debe ser distinta`, `Estancia destino inválida o inactiva` o un cuerpo inválido. |

Tras el movimiento, el responsable de origen deja de ver al usuario. El responsable de destino lo ve como `transferido`. Para volver a permitirle iniciar sesión, el responsable de destino debe usar el flujo de reingreso de [POST /api/v1/usuarios](#post-apiv1usuarios).

## Permisos

### GET /api/v1/permisos

Consulta el catálogo de permisos existentes. Admitido para `presidente` y `responsable`, con Bearer y sin parámetros ni cuerpo.

```http
GET /api/v1/permisos HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Respuesta `200 OK`, ordenada por `clave`:

```json
[
  {"clave": "usuario.crear", "descripcion": "Crear empleados"}
]
```

La lista puede ser `[]`. Un asistente o empleado recibe `403` con `Sin permiso para consultar el catálogo`.

### GET /api/v1/usuarios/{usuario_id}/permisos

Consulta las concesiones de un asistente. El `usuario_id` es un entero y la solicitud se envía sin cuerpo ni parámetros de consulta.

```http
GET /api/v1/usuarios/43/permisos HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Devuelve `200 OK` con un arreglo [PermisoLectura](#permisolectura) ordenado por `clave`, por ejemplo:

```json
[
  {"clave": "usuario.crear", "descripcion": "Crear empleados"}
]
```

Un asistente existente sin concesiones devuelve `200` y `[]`.

| Actor | Alcance o error |
| --- | --- |
| Presidente | Puede consultar asistentes de cualquier estancia. |
| Responsable | Puede consultar asistentes de su estancia. Si carece de estancia, recibe `403`. |
| Asistente | Puede consultar sus propios permisos. Otro `usuario_id` produce `403`. |
| Empleado | Recibe `403`. |

Devuelve `404` con `Asistente no encontrado` cuando el destino no existe, tiene un rol distinto de `asistente` o queda fuera de la estancia autorizada del responsable.

### PUT /api/v1/usuarios/{usuario_id}/permisos/{clave}

Concede un permiso de catálogo a un asistente de la estancia del responsable autenticado. El `usuario_id` debe ser un entero y `clave` debe existir en el catálogo.

```http
PUT /api/v1/usuarios/43/permisos/usuario.crear HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Se envía sin cuerpo y devuelve `204 No Content`. Si la concesión ya existe, también devuelve `204`. La operación es idempotente.

### DELETE /api/v1/usuarios/{usuario_id}/permisos/{clave}

Retira una concesión de un asistente de la estancia del responsable autenticado. Usa los mismos parámetros que la concesión.

```http
DELETE /api/v1/usuarios/43/permisos/usuario.crear HTTP/1.1
Host: 127.0.0.1:8000
Authorization: Bearer <access_token>
```

Se envía sin cuerpo y devuelve `204 No Content`. Si la concesión ya estaba ausente y el asistente y la clave siguen existiendo, también devuelve `204`.

Para ambas operaciones, solo `responsable` con estancia asignada está autorizado. La comprobación del asistente destino usa su rol y estancia, sin filtrar por estatus. Los errores propios son:

| Código | Detalle |
| --- | --- |
| `403` | `Sin permiso para gestionar concesiones`. |
| `404` | `Asistente no encontrado`, si el destino es inexistente, de otra estancia o tiene otro rol. |
| `404` | `Permiso no encontrado`, si la clave no existe en el catálogo. |

Al formar la URL en JavaScript, aplica `encodeURIComponent(clave)` al segmento dinámico. Después de conceder o retirar, vuelve a consultar las concesiones para reflejar el resultado en la interfaz.

## Errores y tratamiento en la interfaz

Los errores controlados por la aplicación normalmente devuelven un objeto con `detail` de tipo cadena.

```json
{"detail": "Sesión inválida o expirada"}
```

Las validaciones estándar de FastAPI devuelven `detail` como arreglo. Por ejemplo, al omitir la causa en una baja:

```json
{
  "detail": [
    {
      "type": "missing",
      "loc": ["body", "causa"],
      "msg": "Field required",
      "input": {}
    }
  ]
}
```

Usa `loc` para asociar errores a campos del formulario. Puede indicar `body`, `query` o `path`. Los elementos también pueden contener metadatos de validación. Las rutas de sesiones reemplazan los errores de validación por el mensaje genérico `Datos de sesión inválidos`.

| Código o condición | Tratamiento en frontend |
| --- | --- |
| `200` / `201` | Leer el JSON. En alta, usar el código para distinguir usuario nuevo de reingreso. |
| `204` | Dar la operación por terminada sin intentar leer JSON. |
| `401` en login | Mostrar `Credenciales inválidas` y permitir corrección manual. |
| `401` en una ruta protegida | Limpiar la sesión local y solicitar autenticación. |
| `403` | Mostrar falta de autorización. Conservar la sesión y revisar el rol, la estancia o las concesiones. |
| `404` | El recurso no está disponible para el actor. Actualizar el listado o cerrar el detalle. |
| `409` | Mostrar el conflicto y refrescar el recurso antes de una nueva acción. |
| `422` | Mostrar los errores de validación y permitir corregir la solicitud. |
| `503` | Mostrar que el servicio está ocupado. Usar `Retry-After: 5` para espaciar otro intento. |
| `500` u otra respuesta inesperada | Mostrar un error general y reportar la operación al equipo de backend. El cuerpo puede ser texto. En la preparación del entorno, revisar PostgreSQL, migraciones y `JWT_SECRET`. |
| Error de red o CORS | Comprobar URL base, disponibilidad del backend y proxy u orígenes permitidos. Puede faltar una respuesta HTTP accesible al navegador. |

Los `401` emitidos por la validación Bearer y el login incluyen `WWW-Authenticate: Bearer`. Algunos chequeos de escritura también pueden emitir `401` durante una actualización concurrente del usuario. Decide el comportamiento a partir del código de estado.

Los conflictos de baja y traslado pueden incluir `El estatus actual impide esta operación`, `El usuario tiene una asistencia en curso` o `Una asistencia futura ya tiene bitácora`.

## Ejemplo de cliente JavaScript

Este ejemplo usa `fetch` con rutas relativas. Requiere el proxy de desarrollo descrito en [Navegador y CORS](#navegador-y-cors), o servir frontend y API bajo el mismo origen. Conserva el token en memoria, por lo que una recarga de página requiere iniciar sesión de nuevo.

```javascript
const API_BASE_URL = "";
let accessToken = null;

async function solicitarApi(
  ruta,
  { method = "GET", body, autenticar = true } = {},
) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (autenticar && accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }

  const response = await fetch(`${API_BASE_URL}${ruta}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (response.status === 204) {
    return { status: 204, data: null };
  }

  const esJson = response.headers.get("Content-Type")?.includes("application/json");
  const data = esJson ? await response.json() : await response.text();

  if (!response.ok) {
    if (response.status === 401 && autenticar) {
      accessToken = null;
    }
    const detail = typeof data === "object" && data !== null ? data.detail : data;
    const mensaje = Array.isArray(detail)
      ? detail.map((item) => `${item.loc.join(".")}: ${item.msg}`).join("\n")
      : String(detail || `Error HTTP ${response.status}`);
    const error = new Error(mensaje);
    error.status = response.status;
    error.detail = detail;
    error.retryAfter = response.headers.get("Retry-After");
    throw error;
  }

  return { status: response.status, data };
}

async function iniciarSesion(correo, password) {
  const { data } = await solicitarApi("/api/v1/sesiones", {
    method: "POST",
    body: { correo, password },
    autenticar: false,
  });
  accessToken = data.access_token;
  return data; // access_token, token_type, expires_at
}

async function cerrarSesion() {
  try {
    await solicitarApi("/api/v1/sesiones/actual", { method: "DELETE" });
  } finally {
    accessToken = null;
  }
}
```

Uso desde el controlador de la interfaz, con credenciales introducidas por el usuario:

```javascript
await iniciarSesion(correoDelFormulario, passwordDelFormulario);
const { data: perfil } = await solicitarApi("/api/v1/sesiones/actual");

if (perfil.rol === "responsable" || perfil.rol === "presidente") {
  const consulta = new URLSearchParams({ limite: "50", offset: "0" });
  const { data: usuarios } = await solicitarApi(`/api/v1/usuarios?${consulta}`);
  // usuarios es un arreglo de UsuarioLectura.
}

if (perfil.rol === "asistente") {
  const { data: permisos } = await solicitarApi(
    `/api/v1/usuarios/${perfil.id}/permisos`,
  );
  const puedeCrearEmpleado = permisos.some((p) => p.clave === "usuario.crear");
  // Usa puedeCrearEmpleado para mostrar la acción de alta.
}
```

Ejemplos independientes de escritura para una sesión de responsable. Sustituye los identificadores por registros del entorno y ejecútalos desde las acciones correspondientes de la interfaz:

```javascript
const alta = await solicitarApi("/api/v1/usuarios", {
  method: "POST",
  body: {
    nombre: "Ana",
    apellido: "López",
    correo: "ana@example.com",
    rol: "empleado",
  },
});
// alta.status es 201 o 200. alta.data contiene usuario y password_inicial.

await solicitarApi(`/api/v1/usuarios/${usuarioId}`, {
  method: "PATCH",
  body: { sala_id: null },
});

await solicitarApi(
  `/api/v1/usuarios/${asistenteId}/permisos/${encodeURIComponent(clavePermiso)}`,
  { method: "PUT" },
);

await cerrarSesion();
```

La capa de interfaz debe capturar los errores del cliente y aplicar el tratamiento correspondiente a `error.status`. Ocultar una acción según rol o permisos ayuda a la navegación. La autorización efectiva siempre se resuelve en el backend.

## Flujos de integración

### Alta de personal

1. Iniciar sesión y consultar el perfil actual.
2. Para un responsable, permitir alta de empleados y asistentes. Para un asistente, consultar sus concesiones y permitir alta de empleados cuando tenga `usuario.crear`.
3. Enviar `POST /api/v1/usuarios` y tratar `201` y `200` como resultados exitosos diferenciados.
4. Mostrar el resultado y la contraseña inicial generada. Un responsable puede refrescar la lista. Un asistente autorizado debe usar los datos de la respuesta, ya que su rol carece de acceso al listado y al detalle de usuarios.

### Traslado y reingreso

1. El responsable de origen envía el traslado con la estancia destino.
2. Tras `204`, refresca el listado de origen. El usuario deja de aparecer en esa estancia y pierde acceso.
3. El responsable de destino consulta el usuario transferido y envía el alta con el mismo correo y rol.
4. Tras `200`, entrega la nueva contraseña inicial al usuario. La cuenta conserva el identificador y recupera el estatus `activo`.

### Asignaciones y datos de catálogo

Los formularios de edición necesitan identificadores reales de salas, tipos de personal y turnos. El formulario de traslado necesita estancias activas. Las consultas de estancias, salas, catálogos y plantillas de turno ya están implementadas; consulta la lista de endpoints y permisos para sus rutas, alcance y estado.

El catálogo de permisos se consulta con `GET /api/v1/permisos`. La creación de nuevas claves de catálogo y la preparación de la primera cuenta responsable requieren administración del entorno. El alta HTTP disponible crea empleados y asistentes.

## Documentación interactiva y fuentes

| Ruta | Método | Acceso | Resultado |
| --- | --- | --- | --- |
| `/docs` | GET y HEAD | Público | `200`, Swagger UI en HTML con GET. |
| `/redoc` | GET y HEAD | Público | `200`, ReDoc en HTML con GET. |
| `/openapi.json` | GET y HEAD | Público | `200`, esquema OpenAPI en JSON con GET. |
| `/docs/oauth2-redirect` | GET y HEAD | Público | `200`, página auxiliar de Swagger UI en HTML con GET. |

Estas rutas se envían sin cuerpo ni parámetros declarados. `HEAD` devuelve encabezados sin cuerpo. La página auxiliar de redirección forma parte de Swagger UI. La autenticación de esta API usa el encabezado Bearer descrito en esta guía.

Con el servidor local iniciado, abre Swagger UI y usa **Authorize** para introducir el token recibido del login. El esquema generado muestra los modelos y las rutas. Algunos errores de negocio y el `200` de reingreso se implementan en los handlers y requieren consultar esta guía además del esquema. [Swagger UI](http://127.0.0.1:8000/docs), [ReDoc](http://127.0.0.1:8000/redoc), [OpenAPI](http://127.0.0.1:8000/openapi.json)

Las fuentes del contrato son el [registro de routers](../../backend/app/api/router.py), los handlers de [sesiones](../../backend/app/api/routes/acceso/sesiones.py), [usuarios](../../backend/app/api/routes/acceso/usuarios.py) y [permisos](../../backend/app/api/routes/acceso/permisos.py), y las [dependencias de autenticación](../../backend/app/dependencias.py).

## Consulta y registro manual de asistencias

`GET /api/v1/asistencias` y `GET /api/v1/asistencias/{asistencia_id}` permiten E sobre sus asistencias, R sobre su estancia, P global y A con `asistencia.ver` sobre su estancia. El permiso se consulta en cada solicitud. Un asistente sin permiso recibe `403`; el detalle fuera de su estancia devuelve `404`.

`PATCH /api/v1/asistencias/{asistencia_id}` admite el registro manual por R o A con `asistencia.registrar`, sobre empleados de su estancia:

```json
{
  "operacion": "registrar_marcas",
  "entrada": "2026-11-26T14:00:00Z"
}
```

Enviar al menos una de las dos marcas con fecha y zona horaria. Omitir un campo conserva su valor y enviar `null` lo borra. R y A con `asistencia.registrar` pueden sobrescribir o borrar marcas. La salida requiere una entrada anterior o igual. Se admite también `corregir_marcas`; el motivo es opcional. Reprogramar o eliminar la asistencia sigue siendo exclusivo de R.

### Sincronización móvil

- **Entrada y salida de E**. Los dos POST aceptan `{"codigo":"12345","latitud":25.7,"longitud":-100.3}` en línea o `{"ocurrido_en":"2026-11-26T14:00:00.000Z","latitud":25.7,"longitud":-100.3}` sin conexión. En el segundo caso se valida la proximidad (200 m), el horario y la ausencia en la fecha local original. Una marca existente se devuelve con `200`; la app adopta la hora confirmada.
- **Bitácora**. Enviar `id` (UUID local), `asistencia_id`, `titulo`, `contenido` y `creado_en` con zona. Se acepta la hora original entre el inicio del turno y una hora después del fin. Respuestas: `201` al crear, `200` al repetir la misma bitácora y `409` ante conflicto. Para el alta en línea se puede omitir la hora.
- **Snapshot**. `GET /api/v1/movil/snapshot` usa el JWT y devuelve `contexto_local` como objeto y listas de `permiso_local`, `estancia`, `sala`, `usuario`, `asistencia` y `bitacora`. Los turnos se seleccionan por solapamiento con los 30 días anteriores, el día actual y los 7 siguientes, incluyendo cualquier asistencia que siga abierta. P recibe únicamente el contexto y su usuario. E recibe su estancia y sus turnos. R y A reciben los datos de su estancia según sus permisos efectivos. La cola de marcas provisionales pertenece al dispositivo. [Frecuencia y aplicación en SQLite](../movil/funcionalidades-sin-conexion.md)

## Consulta de ausencias

`GET /api/v1/ausencias` y `GET /api/v1/ausencias/{ausencia_id}` están implementados:

| Rol | Alcance |
|---|---|
| Empleado | Exclusivamente sus propias ausencias. |
| Responsable | Ausencias de usuarios de su estancia. |
| Presidente | Todas las ausencias. |
| Asistente | Sin acceso; devuelve `403`. |

Ambas rutas requieren sesión válida. El listado admite `usuario_id`, `limite` (1–100, predeterminado 50) y `offset` (desde 0). El filtro nunca amplía el alcance: para E, filtrar por otro usuario devuelve una lista vacía. El detalle ajeno o inexistente devuelve `404`.

La respuesta incluye `id`, `usuario_id`, `tipo` (`permiso` o `vacaciones`), `fecha_inicio`, `fecha_fin` y `solicitud_id` (puede ser `null`). El empleado solo consulta: crear, modificar y eliminar ausencias corresponde al responsable. La modificación y eliminación se limitan a ausencias que aún no han iniciado.

El estado completo y el enlace a cada handler están en [Lista de endpoints y permisos](lista-de-endpoints-y-permisos.md#avance-por-endpoint). Los estados reflejan revisión de implementación, no ejecución de pruebas de integración.
