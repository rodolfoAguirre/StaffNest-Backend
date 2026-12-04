# Funcionalidades sin conexión de la app móvil

El modo sin conexión permite consultar la última descarga autorizada, registrar entradas y salidas provisionales y crear una bitácora. Cada cuenta tiene su propia base local. Las tablas siguientes describen el trabajo previsto para la app Android. **Por implementar** es el estado inicial de seguimiento; la implementación del cliente móvil queda por verificar.

**Roles.** E = Empleado · R = Responsable · A = Asistente (Coordinador en la app, rol `asistente` en SQLite) · P = Presidente. Presidencia participa únicamente en las funciones comunes. Las consultas y operaciones del coordinador se limitan a su estancia y a los permisos efectivos descargados en `permiso_local`.

[Esquema SQLite](../database/staffnest_movil.sql) · [Lista de endpoints y permisos](../api/lista-de-endpoints-y-permisos.md)

## 1. Funciones comunes

| Función | Rol y alcance | Datos y criterio de aceptación | Estado |
|---|---|---|---|
| Acceder con sesión previa | E, R, A y P, en su propia cuenta | Al abrir o reanudar la app, el gestor de sesión de Android comprueba la credencial local, la cuenta de `contexto_local.usuario_id` y la vigencia de la sesión. El primer inicio de sesión requiere conexión. Una sesión vencida, cerrada o con revocación conocida bloquea el acceso a los datos y operaciones. Una revocación remota durante la desconexión se detecta al volver a contactar al backend. | Por implementar |
| Mostrar conexión y última actualización | Todos | Mostrar el estado de conexión del dispositivo y la fecha de la última descarga confirmada (`contexto_local.ultima_actualizacion_en`). Si la fecha es nula, indicar que aún no hay una descarga confirmada. | Por implementar |
| Consultar el estado de los registros propios | Todos los perfiles que hayan generado operaciones | Listar las marcas de `marca_provisional.registrado_por_id` y las bitácoras de `bitacora.creado_por_id` correspondientes a la cuenta activa. Mostrar `estado_sync`; para las bitácoras rechazadas también está disponible `bitacora.motivo_rechazo`. | Por implementar |

## 2. Empleado

| Función | Rol y alcance | Datos y criterio de aceptación | Estado |
|---|---|---|---|
| Consultar perfil | E, propio | Mostrar nombre, apellido, correo, rol, estatus y tipo de personal disponibles en `usuario`. | Por implementar |
| Consultar turnos asignados | E, propios | Mostrar `nombre_turno`, `inicio_programado` y `fin_programado` de sus filas de `asistencia`. La descarga debe cubrir al menos los turnos asignados del día actual. | Por implementar |
| Consultar historial de asistencias | E, propio | Mostrar las entradas, salidas y estatus confirmados en las asistencias descargadas. Identificar por separado cualquier marca provisional del turno. | Por implementar |
| Registrar entrada o salida con GPS | E, sobre un turno propio descargado | Validar la proximidad con el GPS del dispositivo y las coordenadas de la estancia de esa asistencia. Solo si se cumple la validación, guardar en `marca_provisional` el turno, autor, tipo, hora y las coordenadas originales del dispositivo. El radio es de 200 m. Al recuperar conexión, enviar la marca a `POST /asistencias/{id}/entrada` o `POST /asistencias/{id}/salida` según `tipo`. | Por implementar |

## 3. Responsable y coordinador

| Función | Rol y alcance | Datos y criterio de aceptación | Estado |
|---|---|---|---|
| Consultar la estancia | R y A, propia | Mostrar el nombre, la dirección y el estado de la estancia descargada en `estancia`. | Por implementar |
| Consultar salas y plantilla de empleados | R · A con `sala.ver` para salas y `personal.ver` para empleados, en su propia estancia. | Mostrar las salas y los empleados descargados mediante `sala.estancia_id`, `usuario.estancia_id` y `usuario.sala_id`. Un empleado sin sala sigue visible en la plantilla. Mostrar la asignación de la última descarga sin recalcular cobertura ni disponibilidad. | Por implementar |
| Consultar turnos y asistencias del personal | R · A con `asistencia.ver`, en su propia estancia. | Mostrar los horarios programados y las marcas confirmadas de `asistencia`, identificando al empleado mediante `usuario_id`. La descarga debe cubrir al menos los turnos asignados del día actual. | Por implementar |
| Registrar manualmente una entrada o salida | R · A con `asistencia.registrar`, para empleados de su estancia. | Seleccionar la asistencia descargada del empleado y guardar una `marca_provisional` con el tipo, la hora y ambas coordenadas en `NULL`. La asistencia identifica al empleado; `registrado_por_id` identifica a quien captura la marca. Al sincronizar, enviar la marca mediante `PATCH /asistencias/{id}` con el permiso `asistencia.registrar` del coordinador. | Por implementar |
| Crear la bitácora de una asistencia | R · A con `bitacora.crear`, ambos sobre su propia asistencia | Guardar en `bitacora` el autor, la asistencia, la fecha, el título (hasta 150 caracteres) y el contenido. Admitir como máximo una bitácora por asistencia. Al recuperar conexión, enviarla a `POST /bitacoras`. | Por implementar |

La app consulta las claves efectivamente concedidas al coordinador en `permiso_local`. La lectura de turnos y asistencias requiere `asistencia.ver`; la captura manual requiere `asistencia.registrar`. Estas concesiones son independientes. La selección del turno usa la información previamente descargada que el coordinador está autorizado a consultar. `asistencia.crear` autoriza la programación de turnos.

## 4. Sincronización de marcas y bitácoras

| Función | Cuándo aplica | Datos y criterio de aceptación | Estado |
|---|---|---|---|
| Conservar una operación pendiente | Al guardar una marca o bitácora | Persistir la fila con `estado_sync = 'pendiente'`. Las marcas usan un identificador entero local; las bitácoras conservan su identificador UUID de entidad. La operación debe sobrevivir al cierre de la app y al reinicio. Las marcas provisionales se guardan por separado de `asistencia.entrada` y `asistencia.salida`. Para A, la operación requiere `asistencia.registrar` para marcas manuales o `bitacora.crear` para bitácoras. | Por implementar |
| Validar la sesión para sincronizar | Al recuperar comunicación con el backend | Llamar a `GET /sesiones/actual` con la credencial de la cuenta que creó las operaciones. Una sesión inválida bloquea el envío y conserva los pendientes. | Por implementar |
| Enviar una entrada propia | E, marca pendiente de tipo `entrada` | Llamar a `POST /asistencias/{id}/entrada`, usando `marca_provisional.asistencia_id` como `{id}`. Enviar `ocurrido_en`, `latitud` y `longitud` con la sesión del autor. | Por implementar |
| Enviar una salida propia | E, marca pendiente de tipo `salida` | Llamar a `POST /asistencias/{id}/salida`, usando `marca_provisional.asistencia_id` como `{id}`. Enviar `ocurrido_en`, `latitud` y `longitud` con la sesión del autor. | Por implementar |
| Enviar una marca manual | R · A con `asistencia.registrar`, marca pendiente de un empleado de su estancia | Llamar a `PATCH /asistencias/{id}`, usando `marca_provisional.asistencia_id` como `{id}`. Enviar `operacion: registrar_marcas` y el campo `entrada` o `salida` con la hora original. La identidad del JWT debe ser la cuenta que guardó la operación. | Por implementar |
| Enviar una bitácora | R · A con `bitacora.crear`, bitácora propia pendiente | Llamar a `POST /bitacoras` con el UUID de `bitacora.id`, `asistencia_id`, `titulo`, `contenido` y `creado_en`. El servidor obtiene el autor del JWT y la estancia de la asistencia. | Por implementar |
| Reintentar la sincronización | Al recuperar comunicación con el backend y validar la sesión | Repetir la llamada al endpoint que corresponda a cada operación pendiente de esa cuenta, conservando sus datos originales. Un error de red conserva la fila como pendiente. Para un turno con ambas marcas pendientes, enviar la entrada antes que la salida. El backend revalida `asistencia.registrar` o `bitacora.crear` para las operaciones del coordinador. | Por implementar |
| Aplicar el resultado del servidor | Al recibir una respuesta definitiva | Procesar la respuesta del endpoint utilizado para enviar la marca o bitácora. Tras la confirmación, guardar los valores devueltos y cambiar el estado a `sincronizado` en la misma transacción local. Ante un rechazo definitivo, conservarla como `rechazado`; el motivo solo se conserva para bitácoras. Si la sesión perdió validez, bloquear el acceso y conservar las operaciones pendientes de esa cuenta. | Por implementar |

Las rutas usan el prefijo `/api/v1`. El servidor valida el GPS, el horario y las ausencias de E con el instante original. Una marca existente se devuelve con `200`. R y A autorizado pueden reemplazar o borrar la marca.

**Descarga.** Llamar a `GET /movil/snapshot` al iniciar sin caché, al abrir o usar la app si pasaron 10 minutos desde la última descarga exitosa, y al terminar de enviar pendientes tras reconectar. En segundo plano, usar WorkManager con red y un intervalo mínimo de 15 minutos. Evitar descargas simultáneas para la misma cuenta. El rango incluye los 30 días anteriores, hoy y los 7 siguientes en la zona de la estancia, incluidos los turnos que crucen los límites y cualquier asistencia con entrada y sin salida.

**Actualización local.** Aplicar el snapshot en una transacción por cuenta. Reemplazar los permisos y reconciliar las filas visibles por ID, retirando del acceso los datos que salgan del alcance. Conservar las operaciones pendientes o rechazadas y las referencias que necesiten. Ante conflicto por la bitácora única, conservar el rechazo local para revisión. Actualizar `contexto_local.ultima_actualizacion_en` solo al confirmar la transacción. Los fallos de red, `429` y errores temporales del servidor se reintentan.

**Marcas provisionales.** `tipo` admite `entrada` o `salida`. `ocurrido_en` se guarda como texto ISO 8601 en UTC con milisegundos y sufijo `Z`, por ejemplo `2026-11-25T08:30:00.000Z`. `estado_sync` admite `pendiente` (por enviar o reintentar tras un error de red), `sincronizado` (aceptado por el servidor) y `rechazado` (rechazo definitivo que se conserva para revisión). La app no guarda un motivo de rechazo para las marcas.

**Prioridad de marcas.** La app envía cada pendiente con la sesión de `registrado_por_id`. El servidor obtiene el autor y sus permisos a partir del JWT. Si para la misma asistencia y el mismo `tipo` existe una marca del empleado y otra de un responsable o asistente autorizado, prevalece la del usuario privilegiado aunque las marcas lleguen en distinto orden. El servidor debe devolver a cada dispositivo el resultado definitivo para actualizar `estado_sync` y la asistencia confirmada.

**Límite del modo sin conexión.** Las demás funciones requieren conexión. Esto incluye tareas, conjuntos de tareas y sus plantillas, plantillas de turno, incidentes, solicitudes y reportes globales. El horario asignado se lee de `asistencia`. La sesión y el GPS dependen de Android; la app solo persiste los datos previstos en el esquema local.

### Migración de una base SQLite anterior

Ejecutar ambas sentencias en una transacción al actualizar la versión de la base. Las marcas guardadas conservan su estado. Una marca pendiente de E sin coordenadas originales requiere revisión manual.

```sql
ALTER TABLE marca_provisional ADD COLUMN latitud REAL CHECK (latitud BETWEEN -90 AND 90);
ALTER TABLE marca_provisional ADD COLUMN longitud REAL
    CHECK (longitud BETWEEN -180 AND 180 AND ((latitud IS NULL) = (longitud IS NULL)));
```
