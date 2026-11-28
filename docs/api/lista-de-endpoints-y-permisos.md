# Lista de endpoints y permisos

**Roles.** E = Empleado · R = Responsable · A = Asistente · P = Presidente.

**A con clave** significa que el Responsable debe haberle concedido ese permiso al Asistente. Los permisos son independientes y se limitan a su estancia.

Revisión de `main` al 26 de noviembre de 2026, commit [`002fafe`](https://github.com/rodolfoAguirre/StaffNest-Backend/commit/002fafe7ff1ca008326b545e2e0af12eb3fac4e5). Las rutas se muestran sin el prefijo `/api/v1`. Cada ruta implementada enlaza al handler revisado; los parámetros usan su nombre real en el código.

**Estados:** Implementado = handler registrado y compatible con el alcance indicado; Necesita Actualizar = existe, pero falta parte del contrato documentado; Pendiente = sin handler registrado. Testeado se reserva para validación funcional confirmada; esta revisión de código no asigna ese estado.

Actualización puntual del punto 4: CRUD de `task-templates` y consultas, creación, edición y eliminación de `task-set-templates` implementados en esta rama. Se añadió la consulta de un conjunto diario por query id o fecha, unificando las dos rutas antes previstas. Los demás estados conservan la revisión indicada arriba.

## Avance por endpoint

Cada combinación de método y ruta cuenta una vez, incluso cuando comparte fila con otras rutas.

| Estado | Endpoints |
|---|---:|
| Implementado | 56 |
| Necesita Actualizar | 4 |
| Pendiente | 29 |
| Testeado | 0 |
| **Total definido** | **89** |

Hay **60 de 89 endpoints con handler**; 56 cumplen el alcance indicado en esta revisión. El conteo excluye `/health`, `/api/v1/ping` y las rutas automáticas de FastAPI.


## 1. Sesión, cuenta, usuarios y permisos

| Método y ruta | Qué hace | Roles permitidos y alcance | Estado |
|---|---|---|---|
| [`POST /sesiones`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/sesiones.py#L201 "iniciar_sesion") | Inicia sesión y emite el JWT. | Público para iniciar sesión. E, R, A y P pueden autenticarse si el estado de su cuenta lo permite. | Implementado |
| [`GET /sesiones/actual`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/sesiones.py#L247 "obtener_sesion_actual") | Consulta la sesión y el perfil propio. Se usa al recuperar conexión para validar la sesión antes de sincronizar. | E, R, A y P, sobre su propia sesión. | Implementado |
| [`DELETE /sesiones/actual`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/sesiones.py#L252 "cerrar_sesion") | Cierra la sesión del dispositivo. | E, R, A y P, sobre su propia sesión. | Implementado |
| [`PATCH /usuarios/me`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L330 "editar_perfil") | Edita nombre, apellido y correo propios. Normaliza el correo a minúsculas y devuelve 409 si ya está registrado. | E, R, A y P, exclusivamente sobre su propio perfil y con sesión válida. | Implementado |
| `POST /cuenta/password` | Cambia la contraseña y revoca las sesiones existentes. | E, R, A y P, sobre su propia cuenta. | Pendiente |
| `POST /cuenta/recuperacion` | Solicita la recuperación de contraseña. | Público, con respuesta genérica. | Pendiente |
| `POST /cuenta/restablecimiento` | Valida el token y establece la nueva contraseña. | Titular con token de recuperación válido, sin sesión previa. | Pendiente |
| [`POST /usuarios`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L445 "crear_usuario") | Da de alta al usuario y muestra una vez su contraseña inicial. | R puede crear empleados y asistentes de su estancia. A con `usuario.crear` puede crear solo empleados de su estancia, según el PDF. | Implementado |
| [`GET /usuarios`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L359 "listar_usuarios") · [`GET /usuarios/{usuario_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L375 "obtener_usuario") | Lista personal o consulta un perfil administrativo. | P, global · R, en su estancia. A con `personal.ver` consulta personal mediante `GET /estancias/{estancia_id}/personal`. | Implementado |
| [`PATCH /usuarios/{usuario_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L386 "editar_usuario") | Edita cualquier combinación de nombre, apellido, tipo_personal_id, estatus, sala_id y turno_template_id. | R · A con `usuario.modificar`, sobre empleados y asistentes de su estancia, con las mismas reglas para ambos roles. | Implementado |
| [`POST /usuarios/{usuario_id}/baja`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L523 "dar_baja") | Registra la baja y revoca el acceso. | R, sobre empleados y asistentes de su estancia. | Implementado |
| [`POST /usuarios/{usuario_id}/traslado`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L548 "trasladar_usuario") | Traslada al usuario a otra estancia. | R de la estancia de origen, sobre empleados y asistentes. | Implementado |
| [`PATCH /usuarios/{usuario_id}/turno-default`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/usuarios.py#L426 "cambiar_turno_default") | Cambia el turno por defecto del Responsable. | R, solo sobre sí mismo, según P11. | Implementado |
| [`GET /permisos`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/permisos.py#L25 "listar_catalogo_permisos") | Consulta el catálogo de permisos delegables. | R y P según P18. Para A, P18 especifica la consulta de sus propias concesiones. | Implementado |
| [`GET /usuarios/{usuario_id}/permisos`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/permisos.py#L34 "listar_permisos_asistente") | Consulta los permisos concedidos a un asistente. | R para asistentes de su estancia · A para sus propios permisos · P en lectura. | Implementado |
| [`PUT /usuarios/{usuario_id}/permisos/{clave}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/permisos.py#L112 "conceder_permiso") · [`DELETE /usuarios/{usuario_id}/permisos/{clave}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/acceso/permisos.py#L135 "retirar_permiso") | Concede o retira un permiso. | R, exclusivamente sobre asistentes de su estancia. | Implementado |

## 2. Estancias, salas y catálogos

| Método y ruta | Qué hace | Roles permitidos y alcance | Estado |
|---|---|---|---|
| [`GET /estancias`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/estancias.py#L140 "listar_estancias") | Lista estancias. | P, listado global. | Implementado |
| [`GET /estancias/{estancia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/estancias.py#L159 "obtener_estancia") | Consulta el nombre y la dirección de una estancia. | E, R y A para su propia estancia · P para cualquier estancia. | Implementado |
| [`GET /estancias/{estancia_id}/personal`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/estancias.py#L195 "listar_personal_estancia") | Consulta personal, disponibilidad y asignaciones para un turno. | R · A con `personal.ver`, en su estancia · P global, según P02. | Implementado |
| [`GET /estancias/{estancia_id}/autoridades`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/estancias.py#L175 "listar_autoridades") | Lista responsables y asistentes. | E, en su estancia, según R10. | Implementado |
| [`GET /estancias/{estancia_id}/salas`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/salas.py#L125 "listar_salas") | Lista las salas de la estancia. | E y R en su estancia · A con `sala.ver` en su estancia · P en cualquier estancia. | Implementado |
| [`POST /estancias/{estancia_id}/salas`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/salas.py#L162 "crear_sala") | Crea una sala. | R · A con `sala.crear`. | Implementado |
| [`PATCH /salas/{sala_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/salas.py#L185 "editar_sala") | Edita una sala. | R · A con `sala.editar`. | Implementado |
| [`DELETE /salas/{sala_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/salas.py#L209 "eliminar_sala") | Elimina una sala conforme a las reglas de referencias. | R · A con `sala.eliminar`. | Implementado |
| [`GET /catalogos/tipos-personal`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/catalogos.py#L25 "listar_tipos_personal") · [`GET /catalogos/tipos-solicitud`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/catalogos.py#L31 "listar_tipos_solicitud") · [`GET /catalogos/tipos-incidente`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/estancias/catalogos.py#L37 "listar_tipos_incidente") | Consulta los catálogos para formularios y filtros. | E, R, A y P autenticados, según P23. | Implementado |

## 3. Turnos, asistencias y ausencias

| Método y ruta | Qué hace | Roles permitidos y alcance | Estado |
|---|---|---|---|
| [`GET /turno-templates`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/turno_template.py#L136 "listar_turnos") | Lista plantillas de turno con horarios y tolerancias. | R · A con `turno_template.ver`. | Implementado |
| [`POST /turno-templates`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/turno_template.py#L146 "crear_turno") | Crea una plantilla de turno. | R · A con `turno_template.crear`. | Implementado |
| [`PATCH /turno-templates/{plantilla_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/turno_template.py#L165 "editar_turno") | Edita una plantilla de turno. | R · A con `turno_template.editar`. | Implementado |
| [`DELETE /turno-templates/{plantilla_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/turno_template.py#L194 "eliminar_turno") | Elimina una plantilla de turno. | R · A con `turno_template.eliminar`, según P13. | Implementado |
| [`GET /asistencias`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/asistencias.py#L527 "listar_asistencias") · [`GET /asistencias/{asistencia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/asistencias.py#L545 "obtener_asistencia") | Consulta turnos programados, marcas y estatus. | E para las propias · R para su estancia · A con `asistencia.ver` para su estancia · P global. | Implementado |
| [`POST /asistencias`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/asistencias.py#L555 "crear_asistencia") · [`POST /asistencias/rapida`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/asistencias.py#L562 "crear_asistencia_rapida") | Programa un turno individual o el turno por defecto del empleado para hoy. | R · A con `asistencia.crear`. | Implementado |
| [`PATCH /asistencias/{asistencia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/asistencias.py#L570 "editar_asistencia") | Admite `registrar_marcas` para capturar entrada y/o salida sin motivo obligatorio; las marcas existentes solo admiten reenvíos con el mismo valor. R también puede `reprogramar` y `corregir_marcas`. Pendiente: contrato offline con `ocurrido_en` y `registrado_por_id` y prioridad de R/A sobre E independientemente del orden de llegada. | R de la estancia · A con `asistencia.registrar`, solo para registrar marcas de empleados de su estancia. Reprogramar, corregir o borrar marcas corresponde exclusivamente a R. | Necesita Actualizar |
| [`DELETE /asistencias/{asistencia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/asistencias.py#L609 "eliminar_asistencia") | Elimina una asistencia futura que cumpla las condiciones de P19. | R de la estancia. | Implementado |
| [`POST /asistencias/{asistencia_id}/entrada`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/marcas.py#L285 "registrar_entrada") · [`POST /asistencias/{asistencia_id}/salida`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/marcas.py#L296 "registrar_salida") | Implementado en línea: código y proximidad GPS, usando hora del servidor. Pendiente: aceptar hora original y autor de marcas offline, validación offline acordada y prioridad de R/A sobre E. | E, exclusivamente sobre su propia asistencia. | Necesita Actualizar |
| [`GET /estancias/{estancia_id}/codigo-asistencia`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/marcas.py#L269 "obtener_codigo") | Obtiene código de cinco dígitos y su intervalo de validez. El contrato indica cinco minutos; el código actual usa 180 segundos (tres minutos). | R · A con `codigo_asistencia.ver`, exclusivamente en su estancia. | Necesita Actualizar |
| [`GET /ausencias`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/ausencias.py#L259 "listar_ausencias") · [`GET /ausencias/{ausencia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/ausencias.py#L278 "obtener_ausencia") | Consulta permisos y vacaciones registrados. E solo puede leer sus propias ausencias; un detalle ajeno devuelve 404. | E, propias · R, usuarios de su estancia · P, global. A no tiene acceso. Todos requieren sesión válida. | Implementado |
| [`POST /ausencias`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/ausencias.py#L288 "crear_ausencia") · [`PATCH /ausencias/{ausencia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/ausencias.py#L326 "editar_ausencia") · [`DELETE /ausencias/{ausencia_id}`](https://github.com/rodolfoAguirre/StaffNest-Backend/blob/002fafe7ff1ca008326b545e2e0af12eb3fac4e5/backend/app/api/routes/asistencias/ausencias.py#L363 "revocar_ausencia") | Registra ausencias administrativas de empleados de su estancia. Solo permite modificar o eliminar ausencias que aún no han iniciado; valida fechas y solapamientos. | R de la estancia. E y A no pueden crear, modificar ni eliminar ausencias. | Implementado |

## 4. Tareas y plantillas

| Método y ruta | Qué hace | Roles permitidos y alcance | Estado |
|---|---|---|---|
| [`GET /task-templates`](../../backend/app/api/routes/tareas/task_templates.py) | Lista plantillas individuales de la estancia del usuario con ID, nombre y descripción. Devuelve una lista vacía si no hay plantillas. | R · A con `task_template.ver`, exclusivamente en su estancia. | Implementado |
| [`POST /task-templates`](../../backend/app/api/routes/tareas/task_templates.py) | Crea una plantilla en la estancia del actor. Recibe nombre obligatorio (1–150 caracteres, sin espacios extremos) y descripción opcional. Devuelve 201; nombre duplicado globalmente devuelve 409. | R · A con `task_template.crear`, exclusivamente en su estancia. | Implementado |
| [`PATCH /task-templates/{id}`](../../backend/app/api/routes/tareas/task_templates.py) | Edita nombre y/o descripción; exige al menos un campo. Nombre de 1–150 caracteres, sin espacios extremos y no null; descripción admite null. Devuelve 200, 404 si no existe o es de otra estancia y 409 si el nombre ya existe globalmente. Audita cambios efectivos; no modifica tareas ya creadas. | R · A con `task_template.editar`, exclusivamente en su estancia. | Implementado |
| [`DELETE /task-templates/{id}`](../../backend/app/api/routes/tareas/task_templates.py) | Elimina una plantilla sin referencias y registra auditoría. Devuelve 204 sin cuerpo; 404 si no existe o es de otra estancia; 409 si tiene tareas o conjuntos asociados. Conserva los registros relacionados. | R · A con `task_template.eliminar`, exclusivamente en su estancia. | Implementado |
| [`GET /task-set-templates`](../../backend/app/api/routes/tareas/task_set_templates.py) · [`GET /task-set-templates/{id}`](../../backend/app/api/routes/tareas/task_set_templates.py) | Lista conjuntos con id, nombre, descripción y tipo; el detalle incluye miembros con task_template_id, nombre, descripción y orden, ordenados por orden e ID. Listas vacías devuelven []; detalle inexistente o ajeno devuelve 404. | R · A con `task_set_template.ver`, exclusivamente en su estancia. | Implementado |
| [`POST /task-set-templates`](../../backend/app/api/routes/tareas/task_set_templates.py) | Crea un conjunto sin miembros en la estancia del actor y registra auditoría. Recibe nombre (1–150 caracteres, sin espacios extremos), tipo obligatorio (general o especifico) y descripción opcional/null. Devuelve 201 con id, nombre, descripción y tipo. Los miembros se gestionan mediante PUT /task-set-templates/{id}/miembros. | R · A con `task_set_template.crear`, exclusivamente en su estancia. | Implementado |
| [`PATCH /task-set-templates/{id}`](../../backend/app/api/routes/tareas/task_set_templates.py) | Edita nombre, descripción y/o tipo; exige al menos un campo. Nombre de 1–150 caracteres sin espacios extremos; tipo general o especifico; solo descripción admite null. Devuelve 200 o 404 si no existe o es ajeno. Audita cambios efectivos, sin modificar miembros ni conjuntos diarios existentes. | R · A con `task_set_template.editar`, exclusivamente en su estancia. | Implementado |
| `PUT /task-set-templates/{id}/miembros` | Guarda los miembros del conjunto y su orden. | R · A con `task_set_template.editar`. | Pendiente |
| [`DELETE /task-set-templates/{id}`](../../backend/app/api/routes/tareas/task_set_templates.py) | Elimina el conjunto y sus asociaciones de miembros, conservando las plantillas individuales. Devuelve 204; 404 si no existe o es ajeno; 409 si tiene asistencias o conjuntos diarios asociados, sin aplicar cambios. Audita el conjunto y sus miembros anteriores. | R · A con `task_set_template.eliminar`, exclusivamente en su estancia. | Implementado |
| [`GET /daily-task-sets`](../../backend/app/api/routes/tareas/daily_task_sets.py) | Consulta un conjunto con sus tareas ordenadas. Exige exactamente un query: id o fecha (YYYY-MM-DD). P debe indicar estancia_id al consultar por fecha; por ID es opcional. Acepta también barra final. Devuelve 422 para parámetros inválidos y 404 si no existe o está fuera del alcance. Sustituye la ruta /daily-task-sets/{id}. | E solo hoy en su estancia (America/Monterrey) · R para su estancia · A con `daily_task_set.ver` para su estancia · P global. | Implementado |
| [`POST /daily-task-sets`](../../backend/app/api/routes/tareas/daily_task_sets.py) | Crea un conjunto para fecha obligatoria (YYYY-MM-DD), con titulo y texto opcionales/null. task_set_template_id opcional: copia nombre, descripción y orden de sus tareas, inicialmente no completadas y sin sala; exige plantilla general de la misma estancia. Sin plantilla crea el conjunto vacío. Devuelve 201 con tareas; 409 si ya existe para estancia/fecha; 404 para plantilla ajena o inexistente; 422 para tipo no general. Alta y auditoría son atómicas. | R · A con `daily_task_set.crear`, exclusivamente en su estancia. | Implementado |
| [`PATCH /daily-task-sets/{id}`](../../backend/app/api/routes/tareas/daily_task_sets.py) | Edita titulo/texto (admiten null), añade tareas mediante tareas_agregar [{nombre, descripcion?}] y elimina tareas mediante tareas_quitar [id]. Exige un cambio; rechaza IDs repetidos. Solo elimina tareas del propio conjunto (404 si alguna no pertenece). Añade al final y compacta el orden; nuevas tareas sin plantilla/sala y no completadas. No cambia fecha ni plantilla origen. Operación y auditoría atómicas; devuelve 200 con conjunto y tareas. Sin restricción temporal adicional definida. | R · A con `daily_task_set.editar`, exclusivamente en su estancia, incluyendo añadir/quitar tareas. | Implementado |
| [`GET /asistencias/{id}/tasks`](../../backend/app/api/routes/tareas/asistencia_tasks.py) | Consulta tareas ordenadas por orden e ID de una asistencia. Devuelve [] si no tiene tareas; 404 para asistencia inexistente o fuera del alcance; 403 para A sin permiso. | E solo asistencias cuyo usuario_id sea el propio · R en su estancia · A con `asistencias_tasks.ver` en su estancia · P global. | Implementado |
| [`POST /tasks`](../../backend/app/api/routes/tareas/tasks.py) | Añade una tarea al final de un conjunto diario. Recibe daily_task_set_id y nombre (1–150 caracteres, sin espacios extremos), descripción opcional/null. Inicia no completada, sin sala ni plantilla; no admite asistencia_id. Devuelve 201 con la tarea o 404 para conjunto inexistente/ajeno. Audita el alta en la misma transacción. | R · A con `task.crear`, en su estancia. | Implementado |
| `PATCH /tasks/{id}` | Edita el contenido o la sala de una tarea. | R · A con `task.editar`, siguiendo P21. | Pendiente |
| [`DELETE /tasks/{id}`](../../backend/app/api/routes/tareas/tasks.py) | Elimina cualquier tarea de un conjunto diario, incluso completada y sin restricción de fecha. Compacta el orden de las restantes y audita los cambios en una transacción. Devuelve 204 sin cuerpo; 404 si no existe, es de otra estancia o pertenece a una asistencia. | R · A con `task.eliminar`, exclusivamente en su estancia. | Implementado |
| [`PATCH /tasks/{id}/completado`](../../backend/app/api/routes/tareas/tasks.py) | Marca o desmarca una tarea con completado booleano obligatorio. Admite tareas de conjuntos diarios y asistencias de la misma estancia, sin restricción de propietario ni fecha. Devuelve 200 con la tarea; 404 si es inexistente o ajena. Audita cambios efectivos; reenviar el mismo valor no duplica auditoría. | R, A y E en su estancia, sin permiso adicional para A. P sin acceso. | Implementado |

## 5. Solicitudes, incidentes, bitácoras y relevo

| Método y ruta | Qué hace | Roles permitidos y alcance | Estado |
|---|---|---|---|
| `POST /solicitudes` | Crea una solicitud. | E, a nombre propio. | Pendiente |
| `GET /solicitudes` · `GET /solicitudes/{id}` | Lista o consulta solicitudes. | E para las propias · R para su estancia · A con `solicitud.ver` para su estancia · P global. | Pendiente |
| `POST /solicitudes/{id}/aprobar` | Aprueba una solicitud y aplica el efecto correspondiente. | R. P08–P10 también proponen A con `solicitud.resolver` para salida anticipada, aclaración de retraso y cambio de turno. Falta confirmar la delegación para permisos y vacaciones. | Pendiente |
| `POST /solicitudes/{id}/rechazar` | Rechaza una solicitud y registra la resolución. | R según U14. Falta confirmar expresamente si `solicitud.resolver` también autoriza el rechazo por A. | Pendiente |
| `POST /incidentes` | Registra un incidente. | R · A con `incidente.crear`. | Pendiente |
| `GET /incidentes` · `GET /incidentes/{id}` | Lista, filtra o consulta incidentes. | R · A con `incidente.ver`, en su estancia · P global. | Pendiente |
| `PATCH /incidentes/{id}/estado` | Inicia seguimiento, resuelve o descarta un incidente. | R · A con `incidente.gestionar`. | Pendiente |
| `POST /bitacoras` | Crea la bitácora de una asistencia del autor. Al sincronizar, recibe su UUID, `asistencia_id`, `creado_por_id`, título, contenido y `creado_en`; valida al autor y mantiene una bitácora por asistencia. | R · A con `bitacora.crear`, ambos sobre su propia asistencia. | Pendiente |
| `GET /bitacoras` · `GET /bitacoras/{id}` | Lista o consulta bitácoras. | P global según P25. Para R está definida la consulta de la bitácora anterior. El alcance del listado general para R y A queda por precisar. | Pendiente |
| `PATCH /bitacoras/{id}` | Edita una bitácora dentro de la ventana permitida. | R autor · A autor con `bitacora.editar`, según P01. | Pendiente |
| `GET /estancias/{id}/reporte-relevo` | Consulta la bitácora anterior, los incidentes del turno de origen y las tareas diarias pendientes. | R · A con `reporte_relevo.ver`, en su estancia · P global, según P03. | Pendiente |

## 6. Presidencia y auditoría

| Método y ruta | Qué hace | Roles permitidos y alcance | Estado |
|---|---|---|---|
| `GET /presidencia/resumen` | Consulta el panorama general de personal, cobertura, solicitudes e incidentes. | P, global. | Pendiente |
| `GET /presidencia/cobertura` | Consulta personal requerido, programado, presente y faltante. | P, global o filtrado por estancia y sala. | Pendiente |
| `GET /presidencia/estadisticas/asistencia` | Consulta asistencia, ausentismo, retrasos y salidas anticipadas. | P, global. | Pendiente |
| `GET /presidencia/estadisticas/personal` | Consulta distribución y estadísticas históricas de personal. | P, global. | Pendiente |
| `GET /presidencia/movimientos-personal` | Lista altas, bajas y traslados registrados. | P, global. | Pendiente |
| `GET /presidencia/reportes/personal` · `GET /presidencia/reportes/personal.csv` | Consulta o exporta el reporte histórico con los mismos filtros. | P, global. | Pendiente |
| `GET /usuarios/{id}/historial` | Consulta la trayectoria disponible de un usuario. | P, según P25. | Pendiente |
| `GET /auditoria` · `GET /auditoria/{id}` | Consulta eventos de auditoría y su detalle. | P, según P22. | Pendiente |

## Requisitos comunes de sincronización

Para las marcas de entrada/salida, `PATCH /asistencias/{id}` y `POST /bitacoras`, revalidar sesión, permisos y alcance de la estancia en cada solicitud. Los reintentos conservan los datos originales y se resuelven según el estado actual de la asistencia o bitácora. Conservar la hora original en UTC ISO 8601 con milisegundos (`2026-11-25T08:30:00.000Z`). Devolver la confirmación o el rechazo definitivo y los datos confirmados para actualizar SQLite. Los errores de red conservan la operación local pendiente.

## Permisos

| Clave | Descripción |
|---|---|
| `asistencias_tasks.ver` | Consultar tareas de asistencias de la estancia |
| `asistencia.crear` | Programar asistencias |
| `asistencia.registrar` | Registrar manualmente entradas y salidas de empleados de la estancia mediante `PATCH /asistencias/{id}` |
| `asistencia.ver` | Consultar turnos asignados y asistencias del personal de la estancia |
| `bitacora.crear` | Crear una bitácora de una asistencia propia |
| `bitacora.editar` | Editar una bitácora propia dentro del plazo permitido |
| `codigo_asistencia.ver` | Consultar el código vigente de asistencia |
| `daily_task_set.crear` | Crear conjuntos diarios de tareas |
| `daily_task_set.editar` | Editar conjuntos diarios de tareas |
| `daily_task_set.ver` | Consultar conjuntos diarios de tareas |
| `incidente.crear` | Registrar incidentes |
| `incidente.gestionar` | Gestionar el estado de incidentes |
| `incidente.ver` | Consultar incidentes |
| `personal.ver` | Consultar personal por turno en la estancia |
| `reporte_relevo.ver` | Consultar el reporte de relevo |
| `sala.crear` | Crear salas |
| `sala.editar` | Editar salas |
| `sala.eliminar` | Eliminar salas |
| `sala.ver` | Consultar salas de la estancia |
| `solicitud.resolver` | Resolver solicitudes según las reglas de cada tipo |
| `solicitud.ver` | Consultar solicitudes de la estancia |
| `task.crear` | Crear tareas |
| `task.editar` | Editar tareas |
| `task.eliminar` | Eliminar tareas |
| `task_set_template.crear` | Crear plantillas de conjuntos de tareas |
| `task_set_template.editar` | Editar plantillas de conjuntos de tareas |
| `task_set_template.eliminar` | Eliminar plantillas de conjuntos de tareas |
| `task_set_template.ver` | Consultar plantillas de conjuntos de tareas |
| `task_template.crear` | Crear plantillas de tareas |
| `task_template.editar` | Editar plantillas de tareas |
| `task_template.eliminar` | Eliminar plantillas de tareas |
| `task_template.ver` | Consultar plantillas de tareas |
| `turno_template.crear` | Crear plantillas de turno |
| `turno_template.editar` | Editar plantillas de turno |
| `turno_template.eliminar` | Eliminar plantillas de turno |
| `turno_template.ver` | Consultar plantillas de turno |
| `usuario.crear` | Dar de alta empleados en la estancia |
| `usuario.modificar` | Modificar nombre, apellido, tipo de personal, estatus, sala y turno predeterminado de empleados y asistentes de la estancia |

## Cuentas de prueba

| ID | Nombre | Apellido | Correo | Rol | Estatus | estancia_id |
|---:|---|---|---|---|---|---:|
| 1 | Responsable | Prueba | responsable.prueba@example.com | responsable | activo | 1 |
| 2 | Paula | Prueba | presidente@staffnest.test | presidente | activo |  |
| 3 | Rosa | Prueba | responsable.norte@staffnest.test | responsable | activo | 4 |
| 4 | Raul | Prueba | responsable.sur@staffnest.test | responsable | activo | 5 |
| 5 | Andrea | Prueba | asistente.norte@staffnest.test | asistente | activo | 4 |
| 6 | Elena | Prueba | empleado.norte@staffnest.test | empleado | activo | 4 |
| 7 | Erik | Prueba | empleado.sur@staffnest.test | empleado | activo | 5 |
| 8 | Pablo | Prueba | permiso.norte@staffnest.test | empleado | en_permiso | 4 |
| 9 | Vero | Prueba | vacaciones.norte@staffnest.test | empleado | en_vacaciones | 4 |
| 10 | Bruno | Prueba | baja.norte@staffnest.test | empleado | baja | 4 |
| 11 | Tania | Prueba | transferido.sur@staffnest.test | empleado | transferido | 5 |
