# StaffNest-Backend

StaffNest-Backend es la base de la API de StaffNest. La versión `0.1.0` incluye sesiones JWT, administración de usuarios, permisos delegados, comprobaciones HTTP, documentación interactiva y un flujo de integración continua. Docker Compose define la API y PostgreSQL 17. SQLAlchemy define el modelo de datos y Alembic administra las migraciones del esquema.

Para integrar el frontend, consulta la [guía de consumo de endpoints](docs/api/README.md), con autenticación, reglas por rol, solicitudes, respuestas, errores y ejemplos de JavaScript.

Los [modelos y diagramas de base de datos](docs/database/README.md) y la [lista de endpoints y permisos](docs/api/lista-de-endpoints-y-permisos.md) complementan la guía de consumo.

## Índice

- [Estado actual](#estado-actual)
- [Stack tecnológico](#stack-tecnológico)
- [Arquitectura](#arquitectura)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Requisitos previos](#requisitos-previos)
- [Instalación en Windows](#instalación-en-windows)
- [Dependencias](#dependencias)
- [Ejecución local](#ejecución-local)
- [Endpoints](#endpoints)
- [Organización de FastAPI](#organización-de-fastapi)
- [Pruebas automatizadas](#pruebas-automatizadas)
- [Ruff](#ruff)
- [GitHub Actions](#github-actions)
- [Docker y Docker Compose](#docker-y-docker-compose)
- [PostgreSQL](#postgresql)
- [Prometheus y Grafana](#prometheus-y-grafana)
- [Cloudflare Tunnel](#cloudflare-tunnel)
- [Variables de entorno y seguridad](#variables-de-entorno-y-seguridad)
- [Flujo de trabajo con Git](#flujo-de-trabajo-con-git)
- [Solución de problemas](#solución-de-problemas)
- [Próximos pasos](#próximos-pasos)

## Estado actual

| Componente | Estado | Alcance |
| --- | --- | --- |
| API local | Implementada | Sesiones JWT, usuarios, permisos, `GET /health`, `GET /api/v1/ping`, documentación automática y servidor de desarrollo. |
| Pruebas y calidad | Implementadas | Una prueba de integración HTTP con `TestClient` y configuración de Ruff para linting y formato. |
| GitHub Actions | Configurada | Workflow de CI con un job para el backend. |
| Configuración de acceso | Implementada | `Settings` lee las variables de PostgreSQL. La autenticación requiere además `JWT_SECRET`, que Compose recibe del entorno privado. |
| Docker y Compose | Configurados | Imagen de la API, servicio PostgreSQL 17, red de proyecto y volumen persistente. |
| PostgreSQL y Alembic | Implementados | Motor y sesiones de SQLAlchemy y migraciones versionadas. Las rutas de acceso consultan PostgreSQL. |
| Prometheus, Grafana y Cloudflare Tunnel | Preparados, no desplegados | Archivos y overlays opcionales en `infrastructure/`; pendientes de validación en la VM. |
| MinIO | Opcional y pendiente | Previsto como almacenamiento de objetos, sujeto a que el proyecto lo necesite. |

## Stack tecnológico

| Tecnología | Uso en StaffNest |
| --- | --- |
| Python | Runtime del backend. El proyecto admite `>=3.13,<3.14`. |
| FastAPI | Registra rutas HTTP y genera el esquema OpenAPI y sus interfaces de documentación. |
| Uvicorn | Servidor ASGI que ejecuta FastAPI, con recarga automática durante el desarrollo. |
| Pydantic | Validación de datos en FastAPI. `pydantic-settings` lee y valida las variables de conexión a PostgreSQL. |
| Pytest y `httpx2` | Pytest descubre y ejecuta pruebas. `httpx2` es el cliente HTTP declarado para el entorno de pruebas con `TestClient`. |
| Ruff | Ejecuta análisis estático y formatea código Python. |
| GitHub Actions | Ejecuta las verificaciones de integración continua en GitHub. |
| Docker y Docker Compose | Construyen la imagen de la API con `python:3.13-slim` y coordinan los servicios `api` y `db`. |
| PostgreSQL 17 | Base de datos relacional. Compose usa la imagen `postgres:17`. |
| SQLAlchemy `>=2.0,<3` | Define los modelos ORM y administra el motor y las sesiones. |
| Psycopg `>=3,<4` | Controlador de PostgreSQL para Python, instalado como `psycopg[binary]`. |
| Alembic `>=1,<2` | Versiona y aplica cambios al esquema de PostgreSQL. |
| Prometheus y Grafana | Planeados para recolectar métricas y visualizarlas en dashboards, respectivamente. |
| Cloudflare Tunnel | Planeado para dar acceso externo a la API mediante un túnel. |
| MinIO | Almacenamiento de objetos opcional. |

La versión del paquete y de la API es `0.1.0`. [`backend/pyproject.toml`](backend/pyproject.toml) declara rangos para SQLAlchemy, Psycopg y Alembic. Las demás dependencias de Python se declaran sin restricciones de versión.

## Arquitectura

En desarrollo, puedes ejecutar Uvicorn directamente o levantar la API con Compose. Ambas opciones sirven la API en `127.0.0.1:8000`. En Compose, PostgreSQL es accesible como `db:5432` desde la red interna del proyecto. Alembic usa esa red para aplicar migraciones. Las rutas de acceso usan PostgreSQL. `/health`, `/api/v1/ping` y la documentación funcionan de manera independiente de la base de datos.

```mermaid
flowchart LR
    Cliente[Cliente local] --> Backend
    subgraph Compose[Servicios actuales en Docker Compose]
        Backend[FastAPI con Uvicorn · 8000]
        Migracion[Alembic · ejecución manual] --> DB[PostgreSQL 17 · db:5432]
        DB --- Volumen[(postgres_data)]
    end
    subgraph Planeados[Servicios planeados]
        Prometheus[Prometheus · 9090] -.->|Recolecta métricas| Backend
        Grafana[Grafana · 3000] -.->|Consulta métricas| Prometheus
        Tunnel[Cloudflare Tunnel] -.->|Reenvía solicitudes| Backend
        Backend -.-> MinIO[MinIO opcional]
    end
    Externo[Cliente externo] -.-> Tunnel
```

Las líneas punteadas representan conexiones pendientes.

## Estructura del repositorio

```text
StaffNest-Backend/
├── .env.example
├── .github/
│   └── workflows/
│       └── ci.yml
├── .gitignore
├── README.md
├── compose.yaml
├── backend/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── run.py
│   ├── migrations/
│   │   ├── README
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── c218074e6f7c_create_initial_schema.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── router.py
│   │   │   └── routes/
│   │   │       ├── __init__.py
│   │   │       └── health.py
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   └── config.py
│   │   ├── db/
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   └── session.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── asistencia.py
│   │   │   ├── auditoria.py
│   │   │   ├── bitacora.py
│   │   │   ├── estancia.py
│   │   │   ├── incidente.py
│   │   │   ├── sala.py
│   │   │   ├── solicitud.py
│   │   │   ├── tareas.py
│   │   │   ├── tipo_personal.py
│   │   │   ├── turno_template.py
│   │   │   └── usuario.py
│   │   ├── schemas/
│   │   │   └── __init__.py
│   │   └── services/
│   │       └── __init__.py
│   └── tests/
│       └── test_health.py
└── infrastructure/
    ├── cloudflared/
    │   └── config.yml
    ├── grafana/
    │   └── provisioning/
    │       └── datasources/
    │           └── datasource.yml
    └── prometheus/
        └── prometheus.yml
```

| Carpeta | Propósito y contenido actual |
| --- | --- |
| `backend/app/api/` | Agrupa los routers HTTP. Contiene el router principal y la ruta de salud. |
| `backend/app/core/` | `config.py` lee las variables de PostgreSQL y construye la URL de conexión. |
| `backend/app/db/` | Contiene la base declarativa, el motor de SQLAlchemy y la fábrica `SessionLocal`. |
| `backend/app/models/` | Contiene los modelos ORM del esquema inicial. |
| `backend/migrations/` | Contiene el entorno de Alembic y las revisiones versionadas del esquema. |
| `backend/app/schemas/` | Reservada para esquemas de entrada y salida. Solo contiene `__init__.py`. |
| `backend/app/services/` | Reservada para lógica de aplicación. Solo contiene `__init__.py`. |
| `backend/tests/` | Contiene la prueba HTTP de `GET /health`. |
| `infrastructure/` | Contiene archivos vacíos para la futura configuración de Prometheus, Grafana y Cloudflare Tunnel. |
| `.github/workflows/` | Contiene el workflow de integración continua. |

## Requisitos previos

- **Python 3.13** con `pip` y el módulo `venv` para ejecutar el backend.
- **Git** para clonar el repositorio y colaborar.
- **PyCharm** como IDE recomendado. Puedes usar cualquier editor.
- **Docker Desktop con Docker Compose** para levantar la API y PostgreSQL en contenedores desde Windows. Para probar `/health` y la documentación de la API con Uvicorn, basta con Python y sus dependencias.

## Instalación en Windows

1. Abre PowerShell en la carpeta donde quieras clonar el proyecto.

   ```powershell
   git clone https://github.com/rodolfoAguirre/StaffNest-Backend.git
   Set-Location StaffNest-Backend
   ```

2. En PyCharm, usa **File → Open** y selecciona la raíz `StaffNest-Backend`.
3. Desde la raíz del repositorio, crea y activa el entorno virtual. Comprueba que la salida indique Python `3.13.x`.

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python --version
   ```

4. En PyCharm, abre **Settings** con `Ctrl+Alt+S`. Busca la configuración del intérprete del proyecto, selecciona **Add Interpreter → Add Local Interpreter** y elige un entorno existente. Selecciona `.venv\Scripts\python.exe` dentro de la raíz del repositorio. [Guía de intérpretes de PyCharm](https://www.jetbrains.com/help/pycharm/configuring-python-interpreter.html)
5. En la misma terminal con `.venv` activado, entra en `backend` e instala el proyecto con las herramientas de desarrollo.

   ```powershell
   Set-Location backend
   python -m pip install -e ".[dev]"
   ```

6. Desde `backend`, ejecuta el servidor y abre Swagger UI. Este modo funciona sin configurar la base de datos. Para levantar ambos servicios y aplicar el esquema, sigue la guía de [Docker y Docker Compose](#docker-y-docker-compose). [Swagger UI local](http://127.0.0.1:8000/docs)

   ```powershell
   python run.py
   ```

## Dependencias

`backend/pyproject.toml` declara los metadatos del paquete, la versión compatible de Python, las dependencias y la configuración de Pytest y Ruff.

| Grupo | Paquetes | Instalación desde `backend` |
| --- | --- | --- |
| Principales | `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `sqlalchemy`, `psycopg[binary]`, `alembic`, `PyJWT`, `argon2-cffi` | `python -m pip install -e .` |
| Extra `dev` | `httpx2`, `pytest`, `ruff`, además de las dependencias principales | `python -m pip install -e ".[dev]"` |

`-e` instala el proyecto en modo editable, de modo que los cambios al código fuente se reflejan sin reinstalar el paquete. `[dev]` selecciona las dependencias adicionales para pruebas y revisión de código. Setuptools descubre únicamente `app` y sus subpaquetes. Para ejecutar Alembic se necesitan también `alembic.ini` y `migrations/` del repositorio. Si cambias las dependencias en `pyproject.toml`, vuelve a ejecutar la instalación.

## Ejecución local

Con `.venv` activado, ejecuta uno de estos comandos desde `backend`. Ambos enlazan el servidor a `127.0.0.1:8000` y recargan la aplicación cuando detectan cambios en el código.

```powershell
python run.py
```

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- URL base de la API: `http://127.0.0.1:8000`
- Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- Esquema OpenAPI: [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

Presiona `Ctrl+C` en la terminal del servidor para detenerlo.

## Endpoints

La [guía de consumo para frontend](docs/api/README.md) documenta los 16 endpoints de aplicación y las rutas de documentación, con ejemplos de solicitudes y respuestas, validaciones, roles, paginación y errores.

| Grupo | Rutas y operaciones |
| --- | --- |
| Comprobaciones públicas | `GET /health` y `GET /api/v1/ping`. |
| Sesiones | Inicio de sesión, consulta del usuario autenticado y cierre de la sesión actual. |
| Usuarios | Listado, detalle, alta y reingreso, edición, turno propio del responsable, baja y traslado. |
| Permisos | Catálogo, consulta de concesiones y concesión o retirada de permisos a asistentes. |

Las rutas protegidas reciben `Authorization: Bearer <access_token>`. El inicio de sesión necesita una cuenta existente, PostgreSQL preparado y `JWT_SECRET` configurado en el backend. Revisa también los requisitos de proxy o CORS de la guía para consumir la API desde el navegador.

Con el servidor en ejecución puedes probar el endpoint de salud desde otra terminal.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

## Organización de FastAPI

[`main.py`](backend/app/main.py) crea la instancia `FastAPI` e incluye `api_router`. [`api/router.py`](backend/app/api/router.py) agrupa los routers de salud, sesiones, usuarios y permisos, y registra `/api/v1/ping`. Los routers de acceso están en [`api/routes/acceso/`](backend/app/api/routes/acceso/). El router principal se incluye sin prefijo, así que cada ruta conserva el prefijo definido por su router.

**Ejemplo de ampliación.** Para agregar un router, crea un módulo como `backend/app/api/routes/example.py`, define su `APIRouter` y registra sus rutas en él.

```python
from fastapi import APIRouter

router = APIRouter(tags=["Ejemplo"])


@router.get("/example")
def read_example():
    return {"message": "Ejemplo"}
```

En `backend/app/api/router.py`, agrega la importación junto a la del router de salud y la llamada a `include_router` después de crear `api_router`.

```python
from app.api.routes.example import router as example_router

# Después de crear api_router.
api_router.include_router(example_router)
```

## Pruebas automatizadas

Desde `backend`, con el extra `dev` instalado, ejecuta:

```powershell
python -m pytest -v
```

[`test_health.py`](backend/tests/test_health.py) usa `TestClient` para hacer una solicitud a la aplicación en el mismo proceso. Verifica el código `200` y el cuerpo JSON `{"status": "ok"}`. La prueba se ejecuta sin levantar Uvicorn.

Agrega nuevas pruebas como `test_*.py` en `backend/tests/`, que es el directorio configurado en `testpaths`. Puedes ejecutar un archivo específico con `python -m pytest -v tests/test_health.py` desde `backend`.

## Ruff

El análisis estático aplica reglas al código para detectar problemas como nombres indefinidos o importaciones sin uso. El formateador aplica un estilo de presentación uniforme al código.

Ejecuta los comandos desde `backend` con el extra `dev` instalado.

| Comando | Efecto |
| --- | --- |
| `python -m ruff check .` | Reporta problemas de análisis estático sin editar archivos. |
| `python -m ruff format --check .` | Verifica el formato sin editar archivos. |
| `python -m ruff format .` | Aplica el formato y modifica archivos cuando es necesario. |
| `python -m ruff format --diff .` | Muestra los cambios de formato que se aplicarían, sin escribirlos. |

`[tool.ruff]` fija `line-length = 88` como ancho objetivo y `target-version = "py313"` para que Ruff tenga en cuenta la compatibilidad con Python 3.13. El proyecto usa la selección predeterminada de reglas de linting y el estilo de formato predeterminado de Ruff. [Configuración de Ruff](https://docs.astral.sh/ruff/configuration/)

## GitHub Actions

[`StaffNest CI`](.github/workflows/ci.yml) está configurado para ejecutarse con cada `push` a `main` y cada evento `pull_request` aplicable a un PR cuya rama destino sea `main`. El workflow declara permisos de lectura para el contenido.

El único job, `backend-checks`, se ejecuta en `ubuntu-latest`. Usa `actions/checkout@v7` y `actions/setup-python@v7` con Python `3.13`. La caché de `pip` usa `backend/pyproject.toml` para calcular su clave.

Los pasos de consola se ejecutan desde `backend`, en este orden:

1. `python -m pip install --upgrade pip`
2. `python -m pip install -e ".[dev]"`
3. `python -m ruff check .`
4. `python -m ruff format --check .`
5. `python -m pytest -v`

En GitHub, abre **Actions → StaffNest CI** y selecciona una ejecución para consultar los logs de `backend-checks`. También puedes abrir **Checks** en el pull request. Si un paso falla, el job se marca como fallido y los pasos posteriores de verificación se omiten. El bloqueo de merges depende de las reglas de protección de `main` o de los rulesets configurados en GitHub. El workflow actual termina en las verificaciones de CI.

## Docker y Docker Compose

Desde la raíz del repositorio, con Docker Desktop iniciado, crea `.env` si todavía no existe y edítalo para asignar un valor local a `POSTGRES_PASSWORD`. Si tienes Uvicorn ejecutándose directamente en el puerto `8000`, detenlo con `Ctrl+C` antes de levantar Compose.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Guarda el archivo y ejecuta estos comandos desde la raíz.

```powershell
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail 100 api db
Invoke-RestMethod http://127.0.0.1:8000/health
```

[`backend/Dockerfile`](backend/Dockerfile) instala las dependencias principales y arranca Uvicorn en `0.0.0.0:8000` dentro del contenedor, sin recarga automática. [`backend/.dockerignore`](backend/.dockerignore) excluye del contexto archivos de desarrollo, cachés y configuraciones sensibles. Tras cambios en código o dependencias, vuelve a ejecutar `docker compose up -d --build` para reconstruir y actualizar la API.

| Servicio | Acceso | Persistencia |
| --- | --- | --- |
| `api` (`staffnest-api`) | El host publica `127.0.0.1:8000`. | Código incluido en la imagen. |
| `db` (`postgres:17`) | `db:5432` dentro de la red predeterminada de Compose. El host carece de un puerto publicado para PostgreSQL. | `postgres_data` montado en `/var/lib/postgresql/data`. |

Desde la raíz, usa `docker compose stop` para detener los servicios o `docker compose down` para retirar los contenedores y la red del proyecto conservando el volumen de datos.

## PostgreSQL

Compose configura la base de datos `staffnest` y el usuario `staffnest`. SQLAlchemy construye la URL `postgresql+psycopg` a partir de las variables de entorno. La revisión inicial [`c218074e6f7c`](backend/migrations/versions/c218074e6f7c_create_initial_schema.py) crea 17 tablas para estancias, salas, personal, usuarios, turnos, asistencia, solicitudes, incidentes, tareas, bitácora y auditoría.

### Aplicar la migración inicial

El arranque de Compose y el workflow de CI no aplican migraciones. La imagen de la API incluye Alembic como dependencia y copia `app/`, mientras que `alembic.ini` y `migrations/` siguen en el repositorio. Ejecuta la migración en un contenedor temporal del servicio `api` y monta `backend` en modo de solo lectura para que Alembic encuentre ambos archivos y use `db:5432`.

Desde la raíz, después de levantar Compose, verifica que PostgreSQL acepte conexiones TCP. Si aún está arrancando, espera unos segundos y repite el comando antes de continuar.

```powershell
docker compose exec db pg_isready -h 127.0.0.1 -U staffnest -d staffnest
```

Cuando el comando indique `accepting connections`, aplica la revisión y consulta la versión del esquema.

```powershell
$backendPath = (Resolve-Path .\backend).Path
docker compose run --rm --no-deps -v "${backendPath}:/code:ro" api python -B -m alembic upgrade head
docker compose run --rm --no-deps -v "${backendPath}:/code:ro" api python -B -m alembic current
```

En el esquema actual, `current` debe mostrar `0fa5efcc77e0 (head)`. `GET /health` comprueba únicamente que la API responde por HTTP. Usa `alembic current` para comprobar la versión aplicada en PostgreSQL.

## Prometheus y Grafana

El monitoreo está preparado de forma **opcional** en `compose.monitoring.yaml`: Prometheus recolecta las métricas privadas del puerto `api:9000` y Grafana aprovisiona su fuente de datos y el dashboard `StaffNest > API Overview`. Los puertos 9090 y 3000 se publican solo en `127.0.0.1` para acceso mediante túnel SSH. No forma parte del autodeploy. Consulta la [guía de infraestructura](infrastructure/README.md) antes de iniciarlo.

## Cloudflare Tunnel

Cloudflare Tunnel tiene una plantilla **opcional y desactivada** en `compose.tunnel.yaml`. Su configuración se administra en el dashboard de Cloudflare, con destino interno `http://api:8000`; el token vive solo en el `.env` privado de la VM. Antes de activar el túnel, el equipo debe aprobar el hostname y revisar la seguridad pública de la API. Consulta la [guía de infraestructura](infrastructure/README.md).

## Variables de entorno y seguridad

[`.env.example`](.env.example) declara `POSTGRES_PASSWORD` sin valor. Para usar Compose, configura la contraseña en el `.env` de la raíz o en el entorno de la terminal. Agrega también `JWT_SECRET` para habilitar la autenticación. Compose inyecta las siguientes variables en los contenedores correspondientes.

| Variable | Valor en Compose | Uso |
| --- | --- | --- |
| `POSTGRES_HOST` | `db` | Host interno que usa la API. |
| `POSTGRES_PORT` | `5432` | Puerto interno que usa la API. |
| `POSTGRES_DB` | `staffnest` | Nombre de la base de datos para `api` y `db`. |
| `POSTGRES_USER` | `staffnest` | Usuario de PostgreSQL para `api` y `db`. |
| `POSTGRES_PASSWORD` | Obligatoria y sin valor predeterminado | Contraseña para `api` y `db`. |
| `JWT_SECRET` | Se transmite al servicio `api`, con cadena vacía como valor predeterminado | Secreto privado de al menos 32 caracteres, obligatorio para las operaciones con JWT. |

`Settings` lee las variables de PostgreSQL del entorno del proceso al cargar la conexión. `ConfiguracionJWT` lee `JWT_SECRET` al validar o emitir tokens. El archivo `.env` de la raíz sirve a Compose para interpolar estos valores. Uvicorn local puede servir `/health`, `/api/v1/ping` y la documentación sin ese archivo. Al ejecutar Uvicorn directamente, las operaciones de acceso necesitan que las variables estén definidas en el entorno del proceso.

- Mantén `.env`, los archivos locales `.env.*` y `.venv` fuera de Git. [`.gitignore`](.gitignore) ya contempla estos archivos y conserva `.env.example` como plantilla versionable.
- Guarda contraseñas, tokens y credenciales de Cloudflare en un gestor de secretos o en la configuración privada del entorno. Evita incluirlos en commits, logs o ejemplos del README.
- Usa credenciales separadas por entorno y permisos mínimos para producción. Configura el acceso y la exposición de servicios según su función.

## Flujo de trabajo con Git

1. Desde la raíz del repositorio, actualiza `main` y crea una rama de trabajo.

   ```powershell
   git switch main
   git pull --ff-only origin main
   git switch -c docs/actualizar-readme
   ```

2. Realiza tus cambios. Con `.venv` activado y el extra `dev` instalado, ejecuta las verificaciones desde `backend`.

   ```powershell
   Set-Location backend
   python -m ruff check .
   python -m ruff format --check .
   python -m pytest -v
   Set-Location ..
   ```

3. Revisa los cambios, agrega los archivos de tu tarea, crea un commit descriptivo y publica la rama. Este ejemplo corresponde a un cambio de documentación.

   ```powershell
   git status --short
   git diff
   git add README.md
   git commit -m "docs: actualiza la guía de desarrollo"
   git push -u origin docs/actualizar-readme
   ```

4. Abre un pull request hacia `main` y revisa los resultados de **Checks** antes de solicitar la integración.

Como convención de ejemplo, usa ramas `docs/`, `feat/` o `fix/` y mensajes de commit que describan el cambio. Aplica las convenciones del equipo cuando estén definidas.

## Solución de problemas

| Problema | Cómo resolverlo |
| --- | --- |
| `py` falla o Python tiene otra versión | Verifica la instalación de Python 3.13. Si `python --version` ya muestra `3.13.x`, usa `python -m venv .venv` desde la raíz. Si `python` abre Microsoft Store, usa la ruta del ejecutable de Python 3.13 que instalaste. |
| PyCharm no detecta el intérprete | Comprueba desde la raíz con `Test-Path .\.venv\Scripts\python.exe`. Si devuelve `True`, selecciona ese archivo como intérprete local existente. Si devuelve `False`, crea el entorno virtual. |
| `.venv` no está activado o PowerShell bloquea `Activate.ps1` | Desde la raíz, comprueba el intérprete con `python -c "import sys; print(sys.executable)"`. También puedes ejecutar el intérprete directamente sin cambiar la política de PowerShell. Desde `backend`, usa `..\.venv\Scripts\python.exe run.py` o sustituye `python` por esa ruta en los demás comandos. |
| `ModuleNotFoundError` o dependencias ausentes | Confirma el intérprete con `python -c "import sys; print(sys.executable)"`, cambia a `backend` y ejecuta `python -m pip install -e ".[dev]"`. Para Uvicorn, conserva el módulo `app.main:app`. |
| Puerto `8000` ocupado | Identifica el proceso con `Get-NetTCPConnection -LocalPort 8000 -State Listen`. Cierra tu servidor anterior con `Ctrl+C` o, desde `backend`, usa `python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload` y abre `http://127.0.0.1:8001/docs`. |
| Docker no se conecta al motor | Inicia Docker Desktop y espera a que arranque el motor de contenedores Linux. Confirma el acceso con `docker info`. |
| Compose pide `POSTGRES_PASSWORD` | Completa el `.env` de la raíz y valida con `docker compose config --quiet`. |
| Alembic no encuentra `alembic.ini` o no se conecta a PostgreSQL | Ejecuta el comando de migración desde la raíz, con el montaje de `backend` y `db` listo. Si falla la autenticación tras cambiar `.env`, revisa la contraseña del usuario en el volumen existente. Cambiar `.env` por sí solo no actualiza la contraseña de una base de datos ya inicializada. |
| Ruff detecta problemas de formato | Revisa `python -m ruff format --diff .`. Aplica `python -m ruff format .` y repite `python -m ruff format --check .`. |
| Pytest falla | Desde `backend`, ejecuta `python -m pytest -v tests/test_health.py` y revisa el traceback. Si el error ocurre al importar el cliente de pruebas, comprueba que el extra `dev` esté instalado en el intérprete seleccionado. |

## Próximos pasos

1. Integrar las sesiones de PostgreSQL en las rutas que necesiten persistencia y agregar pruebas de integración de base de datos.
2. Definir cómo verificar y aplicar las migraciones en los entornos del proyecto.
3. Instrumentar la API y configurar la recolección de métricas en Prometheus y su visualización en Grafana.
4. Configurar Cloudflare Tunnel con el acceso externo de la API y los controles correspondientes.
5. Evaluar MinIO cuando exista una necesidad concreta de almacenamiento de objetos.
