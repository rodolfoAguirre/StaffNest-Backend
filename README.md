# StaffNest-Backend

StaffNest-Backend es la base de la API de StaffNest. Usa Python 3.13, FastAPI y Uvicorn. La versión `0.1.0` incluye una comprobación de salud HTTP, documentación interactiva y un flujo de integración continua para revisar el código y ejecutar pruebas.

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
| API local | Implementada | `GET /health`, documentación automática y servidor de desarrollo. |
| Pruebas y calidad | Implementadas | Una prueba de integración HTTP con `TestClient` y configuración de Ruff para linting y formato. |
| GitHub Actions | Configurada | Workflow de CI con un job para el backend. |
| Configuración de aplicación | Parcial | `pydantic-settings` está declarado. `.env.example` y `app/core/config.py` están vacíos. |
| Docker y Compose | Pendientes | `backend/Dockerfile` y `compose.yaml` están vacíos. |
| PostgreSQL | Pendiente | `app/db/session.py` está vacío. Faltan la conexión y los modelos. |
| Prometheus, Grafana y Cloudflare Tunnel | Pendientes | Los archivos de infraestructura correspondientes están vacíos. |
| MinIO | Opcional y pendiente | Previsto como almacenamiento de objetos, sujeto a que el proyecto lo necesite. |

## Stack tecnológico

| Tecnología | Uso en StaffNest |
| --- | --- |
| Python | Runtime del backend. El proyecto admite `>=3.13,<3.14`. |
| FastAPI | Registra rutas HTTP y genera el esquema OpenAPI y sus interfaces de documentación. |
| Uvicorn | Servidor ASGI que ejecuta FastAPI, con recarga automática durante el desarrollo. |
| Pydantic | Validación de datos y esquemas en FastAPI. `pydantic-settings` se declara para gestionar configuración cuando existan ajustes de la aplicación. |
| Pytest y `httpx2` | Pytest descubre y ejecuta pruebas. `httpx2` es el cliente HTTP declarado para el entorno de pruebas con `TestClient`. |
| Ruff | Ejecuta análisis estático y formatea código Python. |
| GitHub Actions | Ejecuta las verificaciones de integración continua en GitHub. |
| Docker y Docker Compose | Planeados para empaquetar el backend y coordinar los servicios. |
| PostgreSQL | Base de datos relacional planeada. |
| Prometheus y Grafana | Planeados para recolectar métricas y visualizarlas en dashboards, respectivamente. |
| Cloudflare Tunnel | Planeado para dar acceso externo a la API mediante un túnel. |
| MinIO | Almacenamiento de objetos opcional. |

La versión del paquete y de la API es `0.1.0`. [`backend/pyproject.toml`](backend/pyproject.toml) declara las dependencias de Python sin fijar sus versiones. Las imágenes y versiones de los servicios de infraestructura siguen por definir.

## Arquitectura

Actualmente, el cliente se conecta a Uvicorn en `127.0.0.1:8000` y FastAPI procesa las solicitudes. En la arquitectura planeada, Compose coordinará los contenedores. Los servicios podrán comunicarse por sus nombres dentro de la red de Compose. Los puertos previstos son `8000` para la API, `3000` para Grafana y `9090` para Prometheus. La publicación de esos puertos en el host sigue por definir.

```mermaid
flowchart LR
    subgraph Local[Implementación local]
        Cliente[Cliente local] --> API[FastAPI con Uvicorn · 8000]
    end
    subgraph Compose[Servicios planeados en Docker Compose]
        Backend[Contenedor de la API · 8000] -.-> DB[PostgreSQL]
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
│   ├── pyproject.toml
│   ├── run.py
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
│   │   │   └── session.py
│   │   ├── models/
│   │   │   └── __init__.py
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
| `backend/app/core/` | Reservada para configuración general. `config.py` está vacío. |
| `backend/app/db/` | Reservada para conexión y sesiones de base de datos. `session.py` está vacío. |
| `backend/app/models/` | Reservada para modelos de persistencia. Solo contiene `__init__.py`. |
| `backend/app/schemas/` | Reservada para esquemas de entrada y salida. Solo contiene `__init__.py`. |
| `backend/app/services/` | Reservada para lógica de aplicación. Solo contiene `__init__.py`. |
| `backend/tests/` | Contiene la prueba HTTP de `GET /health`. |
| `infrastructure/` | Contiene archivos vacíos para la futura configuración de Prometheus, Grafana y Cloudflare Tunnel. |
| `.github/workflows/` | Contiene el workflow de integración continua. |

## Requisitos previos

- **Python 3.13** con `pip` y el módulo `venv` para ejecutar el backend.
- **Git** para clonar el repositorio y colaborar.
- **PyCharm** como IDE recomendado. Puedes usar cualquier editor.
- **Docker Desktop con Docker Compose** para la futura ejecución en contenedores en Windows. La API local solo requiere Python y sus dependencias.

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

6. La API actual arranca sin variables de entorno. Desde `backend`, ejecuta el servidor y abre [Swagger UI](http://127.0.0.1:8000/docs).

   ```powershell
   python run.py
   ```

## Dependencias

`backend/pyproject.toml` declara los metadatos del paquete, la versión compatible de Python, las dependencias y la configuración de Pytest y Ruff.

| Grupo | Paquetes | Instalación desde `backend` |
| --- | --- | --- |
| Principales | `fastapi`, `uvicorn[standard]`, `pydantic-settings` | `python -m pip install -e .` |
| Extra `dev` | `httpx2`, `pytest`, `ruff`, además de las dependencias principales | `python -m pip install -e ".[dev]"` |

`-e` instala el proyecto en modo editable, de modo que los cambios al código fuente se reflejan sin reinstalar el paquete. `[dev]` selecciona las dependencias adicionales para pruebas y revisión de código. Si cambias las dependencias en `pyproject.toml`, vuelve a ejecutar la instalación.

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

Todas las rutas de la tabla se consultan con `GET`, esperan una solicitud sin cuerpo y devuelven `200 OK` en una consulta normal. FastAPI registra también `HEAD` para `/openapi.json`, `/docs`, `/docs/oauth2-redirect` y `/redoc`. Una solicitud `HEAD` devuelve los encabezados y el estado `200` sin cuerpo.

| Ruta | Descripción | Parámetros | Ejemplo de respuesta |
| --- | --- | --- | --- |
| `/health` | Confirma que la aplicación responde por HTTP. | Ninguno. | `{"status":"ok"}` |
| `/openapi.json` | Entrega el esquema OpenAPI generado por FastAPI. | Ninguno. | JSON con campos como `"info": {"title": "StaffNest API", "version": "0.1.0"}` y `"paths"`. |
| `/docs` | Muestra la interfaz interactiva Swagger UI. | Ninguno. | HTML con el título `StaffNest API - Swagger UI`. |
| `/docs/oauth2-redirect` | Página auxiliar que FastAPI registra para Swagger UI. La API aún carece de autenticación. | Sin parámetros declarados por FastAPI. | HTML con el script que usa Swagger UI para completar una redirección de OAuth2. |
| `/redoc` | Muestra la documentación con ReDoc. | Ninguno. | HTML con el elemento `<redoc spec-url="/openapi.json">`. |

Con el servidor en ejecución puedes probar el endpoint de salud desde otra terminal.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

## Organización de FastAPI

[`main.py`](backend/app/main.py) crea la instancia `FastAPI` e incluye `api_router`. [`api/router.py`](backend/app/api/router.py) agrupa los routers de [`api/routes/`](backend/app/api/routes/), donde [`health.py`](backend/app/api/routes/health.py) registra el endpoint `/health` con la etiqueta `Health`. El router principal se incluye sin prefijo, así que `/health` queda directamente bajo la URL base.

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

La integración está pendiente. [`backend/Dockerfile`](backend/Dockerfile) y [`compose.yaml`](compose.yaml) están vacíos y `backend/.dockerignore` aún está por crear. La definición de imágenes, servicios, puertos publicados, volúmenes y redes queda pendiente. Para trabajar con la API en esta versión, sigue la [ejecución local](#ejecución-local).

## PostgreSQL

PostgreSQL está previsto como base de datos relacional de la aplicación. Están pendientes el servicio de base de datos, el controlador de Python, la configuración de conexión y los modelos de persistencia. `GET /health` comprueba únicamente que la API responde por HTTP.

## Prometheus y Grafana

Prometheus recolectará las métricas de la API y Grafana las consultará para mostrarlas en dashboards. Los puertos previstos son **9090 para Prometheus** y **3000 para Grafana**. Las configuraciones de recolección y aprovisionamiento están vacías. El endpoint de métricas y los dashboards siguen pendientes.

## Cloudflare Tunnel

Cloudflare Tunnel permitirá dirigir solicitudes externas a la API mediante un conector que inicia la conexión hacia Cloudflare. [`infrastructure/cloudflared/config.yml`](infrastructure/cloudflared/config.yml) está vacío y la integración está pendiente. Cuando se configure, limita las rutas externas a los servicios previstos y mantén PostgreSQL, Prometheus y los demás servicios internos en la red privada, con controles de acceso para cualquier acceso remoto autorizado.

## Variables de entorno y seguridad

[`.env.example`](.env.example) está vacío. En la versión actual el arranque local no requiere crear un `.env`. Cuando se incorporen variables de configuración, crea un archivo `.env` local en la raíz a partir de la plantilla, por ejemplo con `Copy-Item .env.example .env` en un clon nuevo. Incorpora en la plantilla únicamente nombres de variables y valores de ejemplo inocuos.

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
| Ruff detecta problemas de formato | Revisa `python -m ruff format --diff .`. Aplica `python -m ruff format .` y repite `python -m ruff format --check .`. |
| Pytest falla | Desde `backend`, ejecuta `python -m pytest -v tests/test_health.py` y revisa el traceback. Si el error ocurre al importar el cliente de pruebas, comprueba que el extra `dev` esté instalado en el intérprete seleccionado. |

## Próximos pasos

1. Completar la imagen del backend y definir los servicios de Docker Compose.
2. Incorporar PostgreSQL y documentar las variables de conexión cuando estén definidas.
3. Instrumentar la API y configurar la recolección de métricas en Prometheus y su visualización en Grafana.
4. Configurar Cloudflare Tunnel con el acceso externo de la API y los controles correspondientes.
5. Evaluar MinIO cuando exista una necesidad concreta de almacenamiento de objetos.
