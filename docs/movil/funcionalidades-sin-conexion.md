# Funcionalidades sin conexión de la app móvil

El modo sin conexión permite consultar la última descarga autorizada, registrar entradas y salidas provisionales y crear una bitácora. Cada cuenta tiene su propia base local. Las tablas siguientes describen el trabajo previsto para la app Android. **Por implementar** es el estado inicial de seguimiento; la implementación del cliente móvil queda por verificar.

**Roles.** E = Empleado · R = Responsable · C = Coordinador (rol `asistente` en SQLite) · P = Presidente. Presidencia participa únicamente en las funciones comunes. Las consultas y operaciones del coordinador se limitan a su estancia y a los permisos efectivos descargados en `permiso_local`.

[Esquema SQLite](../database/staffnest_movil.sql) · [Lista de endpoints y permisos](../api/lista-de-endpoints-y-permisos.md)

## 1. Funciones comunes

| Función | Rol y alcance | Permiso del coordinador | Datos y criterio de aceptación | Estado |
|---|---|---|---|---|
| Acceder con sesión previa | E, R, C y P, en su propia cuenta | Acceso por rol con sesión válida. | Al abrir o reanudar la app, el gestor de sesión de Android comprueba la credencial local, la cuenta de `contexto_local.usuario_id` y la vigencia de la sesión. El primer inicio de sesión requiere conexión. Una sesión vencida, cerrada o con revocación conocida bloquea el acceso a los datos y operaciones. Una revocación remota durante la desconexión se detecta al volver a contactar al backend. | Por implementar |
| Mostrar conexión y última actualización | Todos | Acceso por rol. | Mostrar el estado de conexión del dispositivo y la fecha de la última descarga confirmada (`contexto_local.ultima_actualizacion_en`). Si la fecha es nula, indicar que aún no hay una descarga confirmada. | Por implementar |
| Consultar el estado de los registros propios | Todos los perfiles que hayan generado operaciones | Acceso por rol a sus propias operaciones. | Listar las marcas de `marca_provisional.registrado_por_id` y las bitácoras de `bitacora.creado_por_id` correspondientes a la cuenta activa. Mostrar `estado_sync` y, cuando haya rechazo, `motivo_rechazo`. | Por implementar |

## 2. Empleado

| Función | Rol y alcance | Permiso del coordinador | Datos y criterio de aceptación | Estado |
|---|---|---|---|---|
| Consultar perfil | E, propio | No aplica a C en esta sección. | Mostrar nombre, apellido, correo, rol, estatus y tipo de personal disponibles en `usuario`. | Por implementar |
| Consultar turnos asignados | E, propios | No aplica a C en esta sección. | Mostrar `nombre_turno`, `inicio_programado` y `fin_programado` de sus filas de `asistencia`. La descarga debe cubrir al menos los turnos asignados del día actual. | Por implementar |
| Consultar historial de asistencias | E, propio | No aplica a C en esta sección. | Mostrar las entradas, salidas y estatus confirmados en las asistencias descargadas. Identificar por separado cualquier marca provisional del turno. | Por implementar |
| Registrar entrada o salida con GPS | E, sobre un turno propio descargado | No aplica a C en esta sección. | Validar la proximidad con el GPS del dispositivo y las coordenadas de la estancia de esa asistencia. Solo si se cumple la validación, guardar en `marca_provisional` el turno, autor, tipo, hora y modalidad `personal_gps`. En este flujo se prescinde del código temporal y se descartan las coordenadas del dispositivo tras la comprobación. | Por implementar |

## 3. Responsable y coordinador

| Función | Rol y alcance | Permiso del coordinador | Datos y criterio de aceptación | Estado |
|---|---|---|---|---|
| Consultar la estancia | R y C, propia | Acceso por rol a su propia estancia. | Mostrar el nombre, la dirección y el estado de la estancia descargada en `estancia`. | Por implementar |
| Consultar salas y plantilla de empleados | R y C, propia estancia y según permisos | `sala.ver` para salas y `personal.ver` para empleados; cada consulta requiere su clave. | Mostrar las salas y los empleados descargados mediante `sala.estancia_id`, `usuario.estancia_id` y `usuario.sala_id`. Un empleado sin sala sigue visible en la plantilla. Mostrar la asignación de la última descarga sin recalcular cobertura ni disponibilidad. | Por implementar |
| Consultar turnos y asistencias del personal | R y C autorizados, propia estancia | `asistencia.ver`. | Mostrar los horarios programados y las marcas confirmadas de `asistencia`, identificando al empleado mediante `usuario_id`. La descarga debe cubrir al menos los turnos asignados del día actual. | Por implementar |
| Registrar manualmente una entrada o salida | R y C autorizados, para un empleado de su estancia | `asistencia.registrar`. | Seleccionar la asistencia descargada del empleado y guardar una `marca_provisional` con modalidad `manual`. La asistencia identifica al empleado; `registrado_por_id` identifica a quien captura la marca. Al sincronizar, enviar la marca mediante `PATCH /asistencias/{id}` con el permiso `asistencia.registrar` del coordinador. | Por implementar |
| Crear la bitácora de una asistencia | R · C con `bitacora.crear`, ambos sobre su propia asistencia | `bitacora.crear`, sobre su propia asistencia. | Guardar en `bitacora` el autor, la asistencia, la fecha, el título (hasta 150 caracteres) y el contenido. Admitir como máximo una bitácora por asistencia. | Por implementar |

La app consulta las claves efectivamente concedidas al coordinador en `permiso_local`. La lectura de turnos y asistencias requiere `asistencia.ver`; la captura manual requiere `asistencia.registrar`. Estas concesiones son independientes. La selección del turno usa la información previamente descargada que el coordinador está autorizado a consultar. `asistencia.crear` autoriza la programación de turnos.

## 4. Sincronización de marcas y bitácoras

| Función | Cuándo aplica | Permiso del coordinador | Datos y criterio de aceptación | Estado |
|---|---|---|---|---|
| Conservar una operación pendiente | Al guardar una marca o bitácora | `asistencia.registrar` para marcas manuales o `bitacora.crear` para bitácoras. | Generar una sola vez el UUID de `id` y persistir la fila con `estado_sync = 'pendiente'`. La operación debe sobrevivir al cierre de la app y al reinicio. Las marcas provisionales se guardan por separado de `asistencia.entrada` y `asistencia.salida`. | Por implementar |
| Reintentar la sincronización | Al recuperar comunicación con el backend y validar la sesión | El backend revalida `asistencia.registrar` para marcas manuales o `bitacora.crear` para bitácoras. | Enviar automáticamente las operaciones pendientes de esa cuenta con su UUID original. Un error de red conserva la fila como pendiente. Para un turno con ambas marcas pendientes, enviar la entrada antes que la salida. El backend debe reconocer el UUID en los reintentos para evitar duplicados. | Por implementar |
| Aplicar el resultado del servidor | Al recibir una respuesta definitiva | Procesamiento local del resultado autorizado por el backend. | Tras la confirmación, guardar los valores devueltos y cambiar el estado a `sincronizado` en la misma transacción local. Ante un rechazo de la operación, conservarla como `rechazado` con su motivo para revisión. Si la sesión perdió validez, bloquear el acceso y conservar las operaciones pendientes de esa cuenta. | Por implementar |

**Límite del modo sin conexión.** Las demás funciones requieren conexión. Esto incluye tareas, conjuntos de tareas y sus plantillas, plantillas de turno, incidentes, solicitudes y reportes globales. El horario asignado se lee de `asistencia`. La sesión y el GPS dependen de Android; la app solo persiste los datos previstos en el esquema local.
