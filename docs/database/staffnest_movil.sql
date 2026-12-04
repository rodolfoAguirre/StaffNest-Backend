-- StaffNest: esquema inicial de SQLite para una cuenta en un dispositivo.
-- Usar un formato ISO 8601 uniforme y la misma referencia temporal para todas las fechas.
-- Activar las claves foráneas en cada conexión antes de iniciar una transacción.
PRAGMA foreign_keys = ON;

BEGIN TRANSACTION;

CREATE TABLE estancia (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    calle TEXT,
    numero_exterior TEXT,
    colonia TEXT,
    codigo_postal TEXT,
    ciudad TEXT,
    municipio TEXT,
    estado TEXT,
    activo INTEGER NOT NULL CHECK (activo IN (0, 1)),
    latitud REAL NOT NULL CHECK (latitud BETWEEN -90 AND 90),
    longitud REAL NOT NULL CHECK (longitud BETWEEN -180 AND 180)
);

CREATE TABLE sala (
    id INTEGER PRIMARY KEY,
    estancia_id INTEGER NOT NULL REFERENCES estancia(id),
    nombre TEXT NOT NULL,
    min_personal_requerido INTEGER NOT NULL
);

CREATE TABLE usuario (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    apellido TEXT NOT NULL,
    correo TEXT,
    -- La aplicación muestra el rol asistente como Coordinador.
    rol TEXT NOT NULL CHECK (rol IN ('presidente', 'responsable', 'asistente', 'empleado')),
    estatus TEXT NOT NULL CHECK (estatus IN ('activo', 'baja', 'transferido', 'en_vacaciones', 'en_permiso')),
    tipo_personal_nombre TEXT,
    estancia_id INTEGER REFERENCES estancia(id),
    sala_id INTEGER REFERENCES sala(id)
);

CREATE TABLE contexto_local (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    usuario_id INTEGER NOT NULL REFERENCES usuario(id),
    sesion_expira_en TEXT NOT NULL,
    ultima_actualizacion_en TEXT
);

-- Permisos efectivos de la cuenta a la que pertenece esta base.
CREATE TABLE permiso_local (
    clave TEXT PRIMARY KEY NOT NULL
);

-- Turno asignado y marcas confirmadas por el servidor.
CREATE TABLE asistencia (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuario(id),
    estancia_id INTEGER NOT NULL REFERENCES estancia(id),
    nombre_turno TEXT NOT NULL,
    inicio_programado TEXT NOT NULL,
    fin_programado TEXT NOT NULL,
    entrada TEXT,
    salida TEXT,
    estatus_entrada TEXT CHECK (estatus_entrada IN ('a_tiempo', 'entrada_temprana', 'entrada_tardia', 'ausente')),
    CHECK (fin_programado > inicio_programado),
    CHECK (salida IS NULL OR (entrada IS NOT NULL AND salida >= entrada))
);

CREATE INDEX ix_asistencia_usuario_inicio ON asistencia (usuario_id, inicio_programado);
CREATE INDEX ix_asistencia_estancia_inicio ON asistencia (estancia_id, inicio_programado);

-- Identificador local de cada marca pendiente.
CREATE TABLE marca_provisional (
    id INTEGER PRIMARY KEY,
    asistencia_id INTEGER NOT NULL REFERENCES asistencia(id),
    registrado_por_id INTEGER NOT NULL REFERENCES usuario(id),
    tipo TEXT NOT NULL CHECK (tipo IN ('entrada', 'salida')),
    -- Instante UTC en ISO 8601 con milisegundos, p. ej. 2026-11-25T08:30:00.000Z.
    ocurrido_en TEXT NOT NULL,
    -- Posición del dispositivo al validar el GPS. La captura manual deja ambas en NULL.
    latitud REAL CHECK (latitud BETWEEN -90 AND 90),
    longitud REAL CHECK (longitud BETWEEN -180 AND 180),
    -- pendiente: por enviar o reintentar; sincronizado: aceptado; rechazado: rechazo definitivo.
    estado_sync TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (estado_sync IN ('pendiente', 'sincronizado', 'rechazado')),
    CHECK ((latitud IS NULL) = (longitud IS NULL))
);

CREATE TABLE bitacora (
    id TEXT PRIMARY KEY NOT NULL,
    asistencia_id INTEGER NOT NULL UNIQUE REFERENCES asistencia(id),
    creado_por_id INTEGER NOT NULL REFERENCES usuario(id),
    titulo TEXT NOT NULL CHECK (length(titulo) <= 150),
    contenido TEXT NOT NULL,
    creado_en TEXT NOT NULL,
    estado_sync TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (estado_sync IN ('pendiente', 'sincronizado', 'rechazado')),
    motivo_rechazo TEXT
);

COMMIT;
