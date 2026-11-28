# Despliegue de StaffNest

Desde la raíz, `docker compose up -d --build` levanta los cinco servicios de `compose.yaml`. En una VM existente conserva el proyecto Compose y sus volúmenes. El despliegue de GitHub Actions usa el proyecto `staffnest-backend`.

## Preparar la VM una vez

1. Crea el archivo privado `.env` a partir de `.env.example` si es una instalación nueva. Configura `POSTGRES_PASSWORD`, `JWT_SECRET` (al menos 32 caracteres), `ASISTENCIA_CODE_SECRET` y `GRAFANA_ADMIN_PASSWORD`. Conserva los valores que ya existan en la VM.
2. Localiza el JSON del túnel `d57f0087-4135-452a-b3c8-dfd17281d868` creado por Cloudflare. Para ejecución manual puedes colocarlo en `infrastructure/cloudflared/credentials.json`. Para el runner indica su **ruta absoluta fuera del checkout** en `CLOUDFLARED_CREDENTIALS_FILE` dentro de `$HOME/StaffNest-Backend/.env`. Usa el mismo archivo para despliegues manuales y automáticos.
3. Da acceso de lectura al UID que ejecutará el conector. En Docker Engine convencional puedes conservar el JSON con modo `600` y poner el UID numérico de su propietario en `CLOUDFLARED_UID`. El valor predeterminado es `65532`.
4. Confirma en Cloudflare que el registro DNS de `api.staffnest.dpdns.org` apunta al túnel indicado. Si falta, créalo una vez desde un host autenticado con `cloudflared tunnel route dns d57f0087-4135-452a-b3c8-dfd17281d868 api.staffnest.dpdns.org`. El conector usa HTTP/2 y necesita salida TCP por el puerto 7844.

## Reemplazar una instalación existente

Antes de detener los contenedores, identifica el proyecto y los montajes en la VM:

```bash
docker ps --format 'table {{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Label "com.docker.compose.service"}}'
docker inspect --format '{{range .Mounts}}{{println .Type .Name .Source "->" .Destination}}{{end}}' NOMBRE_DEL_CONTENEDOR
```

Repite el segundo comando para PostgreSQL, Grafana y Prometheus. Si el tipo es `volume`, copia el campo `.Name` del destino indicado al `.env` privado. Esto también funciona con volúmenes anónimos que tengan un nombre largo.

| Destino en el contenedor anterior | Variable del nuevo Compose |
| --- | --- |
| `/var/lib/postgresql/data` (PostgreSQL 17) | `POSTGRES_VOLUME_NAME` |
| `/var/lib/grafana` | `GRAFANA_VOLUME_NAME` |
| `/prometheus` | `PROMETHEUS_VOLUME_NAME` |

Verifica cada nombre con `docker volume inspect NOMBRE`. Si el tipo es `bind`, si los datos viven en la capa del contenedor o si PostgreSQL usa otra versión mayor, conserva el stack activo hasta adaptar el montaje o preparar la migración. Para servicios nuevos puedes dejar la variable correspondiente sin definir.

Prepara el nuevo archivo de configuración y las credenciales antes de la ventana de mantenimiento. Con el nuevo Compose ejecuta `docker compose config --volumes` y revisa los nombres físicos en `docker compose config --format json | python3 -c 'import json,sys; print({k:v["name"] for k,v in json.load(sys.stdin)["volumes"].items()})'`. Las tres asignaciones deben coincidir con los datos que quieres conservar.

Detén el proyecto desde el despliegue anterior con `docker compose down`, usando los mismos archivos, perfiles y nombre de proyecto con los que arrancó. Incluye el overlay anterior si inició Grafana o Prometheus. Si un conector antiguo corre como servicio del host, identifica si pertenece a este mismo túnel antes de retirarlo. **Omite `-v` y evita `docker volume prune`.** Si existen varios proyectos, limita la operación a los contenedores de StaffNest.

Desde el nuevo despliegue ejecuta `docker compose up -d --build`. Repite `docker inspect` sobre los contenedores nuevos y confirma los nombres de los volúmenes, un registro conocido de PostgreSQL y los datos históricos del monitoreo.

## Arranque y comprobación

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail=40 cloudflared
curl -fsS http://127.0.0.1:8000/health
curl -fsS https://api.staffnest.dpdns.org/health
```

El conector debe registrar una conexión con Cloudflare. La comprobación HTTPS recorre DNS, el túnel y la API. Un error local de permisos al abrir el JSON se resuelve revisando su propietario y el UID configurado.

| Servicio | Acceso |
| --- | --- |
| API | `127.0.0.1:8000` en la VM y el hostname público del túnel |
| PostgreSQL | `db:5432` dentro del proyecto |
| Prometheus | `127.0.0.1:9090` en la VM. Recolecta `api:9000/metrics` cada 15 segundos |
| Grafana | `127.0.0.1:3000` en la VM. Usa la fuente `http://prometheus:9090` |
| cloudflared | Envía las solicitudes del hostname configurado a `http://api:8000`. La última regla responde 404 para los demás hostnames |

Para abrir Grafana y Prometheus desde otra computadora, ejecuta:

```bash
ssh -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 USUARIO@HOST_VM
```

Abre `http://localhost:3000` y selecciona **Dashboards > StaffNest > API Overview**. En Prometheus, `up{job="staffnest-api"}` debe valer `1` después de la primera recolección.
