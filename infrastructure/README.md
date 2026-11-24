# Observabilidad y Cloudflare Tunnel para StaffNest

Estos servicios son **opcionales**, separados del `compose.yaml` utilizado por
GitHub Actions. No se despliegan automáticamente al subir una rama o al
fusionar el PR. El túnel público permanece desactivado hasta aprobar su uso.

## Componentes

| Servicio | Función | Acceso |
| --- | --- | --- |
| FastAPI | API de StaffNest | `127.0.0.1:8000` en la VM |
| FastAPI metrics | Contadores, latencia y errores | `api:9000/metrics` SOLO en red Docker |
| Prometheus | Recolectar métricas cada 15 segundos | `127.0.0.1:9090` en la VM |
| Grafana | Dashboard de salud, tráfico, errores y p95 | `127.0.0.1:3000` en la VM |
| Cloudflare Tunnel | Opción de publicar SOLO la API | HTTPS, pendiente de activación |

Las etiquetas de métricas usan el patrón de ruta (por ejemplo,
`/api/v1/usuarios/{id}`) y nunca URLs o query strings completos, nombres,
correos o tokens. Esto evita exposiciones accidentales y cardinalidad excesiva.

## 1. Requisitos de la VM

- Docker Engine y plugin `docker compose`.
- SSH a la VM del Tec. No hace falta instalar Docker en tu Mac/Kali si
  vas a ejecutar los servicios en el servidor del equipo.
- El archivo privado `$HOME/StaffNest-Backend/.env` del despliegue actual.
  **NO reemplazarlo ni subirlo a GitHub.**
- Acceso al código actualizado una vez que el PR sea revisado y fusionado.

Primero, comprobar sin modificar nada:

```bash
docker --version
docker compose version
docker ps
```

## 2. Preparar secretos sin publicarlos

En el archivo **ya existente** `$HOME/StaffNest-Backend/.env` de la VM,
conservar `POSTGRES_PASSWORD` y `JWT_SECRET` actuales. Agregar:

```dotenv
ENABLE_PROMETHEUS_METRICS=true
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=CAMBIAR_POR_UN_VALOR_ALEATORIO_FUERTE
```

Usar un valor diferente de la contraseña de SSH y evitar registrarlo en
capturas, chats, comandos o commits. Restringir permisos del archivo:

```bash
chmod 600 "$HOME/StaffNest-Backend/.env"
```

## 3. Comprobar la configuración y levantar monitoreo

Situarse en el clon actualizado del repo (no asumir que la carpeta usada
por GitHub Actions es el mismo directorio que el `.env`). Ejecutar:

```bash
docker compose --project-name staffnest-backend \
  --env-file "$HOME/StaffNest-Backend/.env" \
  -f compose.yaml -f compose.monitoring.yaml config --quiet

docker compose --project-name staffnest-backend \
  --env-file "$HOME/StaffNest-Backend/.env" \
  -f compose.yaml -f compose.monitoring.yaml \
  up -d --build api prometheus grafana

docker compose --project-name staffnest-backend \
  --env-file "$HOME/StaffNest-Backend/.env" \
  -f compose.yaml -f compose.monitoring.yaml ps

curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:9090/-/healthy
```

Si la VM aún no tiene el contenedor PostgreSQL levantado, revisar primero
el estado con `docker compose ps` y coordinar el arranque de `db` con el equipo.
No eliminar los volúmenes existentes ni ejecutar `docker compose down -v`.

El job actual de GitHub Actions **solo despliega la API con el Compose base**.
Dejar `ENABLE_PROMETHEUS_METRICS=true` en el .env privado evita que una
recreación posterior de la API desactive el puerto interno de métricas.

## 4. Abrir Grafana de manera privada por SSH

Desde tu Mac (la IP/host y el usuario son los datos reales de acceso a la VM):

```bash
ssh -L 3000:127.0.0.1:3000 \
    -L 9090:127.0.0.1:9090 USUARIO@HOST_VM
```

Después abrir `http://localhost:3000`, iniciar sesión con el usuario
y contraseña configurados y abrir **Dashboards > StaffNest > API Overview**.
También puedes usar `http://localhost:9090` en el navegador local.

PromQL para comprobar la conexión:

```promql
up{job="staffnest-api"}
```

El valor debe ser `1`. Si es `0`, revisar el estado de los servicios y los
logs de Prometheus. Si los paneles HTTP están vacíos, generar tráfico:

```bash
curl -fsS http://127.0.0.1:8000/api/v1/ping
```

## 5. Cloudflare Tunnel: activación separada

Esta fase **requiere aprobación para publicar la API y configurar el
hostname, DNS y reglas de acceso**. Nunca publicar secretos.

1. Crear o usar una cuenta Cloudflare y un dominio DNS administrado allí.
2. En Cloudflare Zero Trust, crear un *remotely managed tunnel*.
3. Configurar el hostname público autorizado y el servicio
   `http://api:8000`. `api` es el nombre del contenedor dentro de Compose.
4. Guardar el token de túnel **solo** en
   `$HOME/StaffNest-Backend/.env` como `CLOUDFLARE_TUNNEL_TOKEN=...`.
5. Una vez revisada la seguridad y autorizado el acceso público, iniciar
   explícitamente el conector:

```bash
docker compose --project-name staffnest-backend \
  --env-file "$HOME/StaffNest-Backend/.env" \
  -f compose.yaml -f compose.tunnel.yaml \
  --profile tunnel up -d cloudflared

docker compose --project-name staffnest-backend \
  --env-file "$HOME/StaffNest-Backend/.env" \
  -f compose.yaml -f compose.tunnel.yaml \
  --profile tunnel logs --tail=80 cloudflared
```

No usar `localhost:8000` como origen del túnel dentro de Docker. No exponer
los puertos 5432, 9090, 3000 o 9000 mediante Cloudflare. Antes de hacer
pública la API, confirmar autenticación, control de permisos, rate limiting,
política de CORS y que Swagger y otros endpoints de desarrollo no divulguen
información no deseada.

## 6. Pruebas y reversión

Ejecutar `python -m pytest` en `backend/` y revisar los checks del PR.
Los archivos YAML pueden validarse con `docker compose config --quiet`
en una máquina con Docker. Confirmar el acceso a Grafana, la fuente
Prometheus y el panel `up`.

Para detener **solo** los servicios nuevos sin eliminar datos:

```bash
docker compose --project-name staffnest-backend \
  --env-file "$HOME/StaffNest-Backend/.env" \
  -f compose.yaml -f compose.monitoring.yaml stop grafana prometheus
```

Detener el túnel separadamente con `docker compose -f compose.yaml
-f compose.tunnel.yaml --profile tunnel stop cloudflared` usando los mismos
`--project-name` y `--env-file` anteriores.

No eliminar `postgres_data`. Las métricas están diseñadas para un
único worker Uvicorn; si se habilitan varios, hay que añadir una estrategia
multiproceso para la biblioteca Prometheus.
