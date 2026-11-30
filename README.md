# Proyecto de reconocimiento — versión corregida

Este repositorio contiene el código con **todas** las correcciones de la
revisión aplicadas e integradas entre sí (no son parches aislados: por
ejemplo, el nuevo `_nmap.py` ya asume la estructura plana que `_filtro.py`
espera, y `Workflow_.py` ya usa el cliente único de `temporal_client_factory.py`).

## Verificación realizada antes de la entrega

No se pudo ejecutar el stack completo (Docker no está disponible en el
entorno donde se generó esta entrega), pero sí se verificó, con las
herramientas reales (no simuladas):

- **Sintaxis**: los 34 archivos `.py` compilan sin errores (`py_compile`).
- **Lint**: `ruff check` (reglas E, F — bugs reales) pasa sin errores.
- **Imports reales**: cada módulo de `core/`, `tools/`, `graph/`,
  `temp_workflows/` y `app/` se importó con las dependencias reales
  instaladas (FastAPI, SQLAlchemy, Temporal SDK, LangGraph, dnspython,
  xmltodict, redis-py), sin mocks.
- **Grafo de LangGraph**: `graph_config.config_grafo()` compila
  correctamente con el edge combinado `["nmap","nuclei"] -> "filtro"`.
- **FastAPI**: la app se instancia y solo expone `/health` (sin
  `/docs`/`/redoc`/`/openapi.json`, punto 5.3).
- **Servidor de sockets real**: se abrió un servidor TCP real en
  `127.0.0.1` y se probaron conexiones reales (token válido/inválido,
  header no numérico, dominio válido) contra `handle_client`.
- **Subprocesos reales**: `run_cmd` se probó con procesos reales
  (`echo`, `sleep` con timeout) para confirmar que mata el proceso sin
  doble-kill.
- **Lógica de negocio con datos simulados** (sin red/BD real):
  - `_filtro.py` con resultados de nmap/nuclei sintéticos → confirma
    estructura plana (1.3), detección de login por segmento exacto (1.12)
    y escritura atómica del JSON (9.1).
  - `_nmap.py` con `scanner_una_ip` mockeado → confirma deduplicación por
    IP única (4.1) y reparto correcto a los dominios que comparten CDN.
  - `_nuclei.py` con `_escanear_lote` mockeado → confirma que "sin
    hallazgos" no es un fallo (1.5) pero "todos los lotes fallaron" sí
    lo es, y que la atribución de hallazgos es por host exacto, no por
    prefijo de cadena (1.6).
- **YAML/TOML**: `docker-compose.yml`, `docker-compose.dev.yml`,
  `ci-cd.yml` y `pyproject.toml` se parsearon sin errores.
- **nginx**: verificación estructural de balance de llaves y terminadores
  de directiva en ambos templates (no se pudo correr `nginx -t` real sin
  Docker).

Lo que **no** se pudo probar en este entorno (requiere Docker/red externa
o secretos reales) y debes validar tú antes de desplegar:
- `docker compose config` / `docker compose up` del stack completo.
- `nginx -t` real contra los binarios de nginx.
- Flujo end-to-end contra Temporal/Postgres/Redis reales.
- Las URLs y checksums de descarga de amass/nuclei en el `Dockerfile`
  (verifica que correspondan a la versión exacta que quieres fijar).
- El flag `-dir` de amass contra la versión 5.1.1 exacta (su CLI cambió
  entre versiones mayores, según se señaló en el punto 3.8 de la revisión).

## Arranque local (desarrollo)

```bash
cp .env.example .env
# Edita .env: genera tus propios secretos con:
#   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
# Configura DOMINIOS_AUTORIZADOS con los dominios que SÍ tienes permiso
# de escanear (punto 5.8) -- si lo dejas vacío, no hay restricción de alcance.

# Genera el htpasswd para la UI de Temporal:
htpasswd -c nginx/.htpasswd admin

# Si quieres TLS en el stream de ingesta (recomendado, ver punto 5.5):
openssl req -x509 -nodes -newkey rsa:2048 \
  -keyout nginx/certs/server.key -out nginx/certs/server.crt \
  -days 825 -subj "/CN=ingest.local"

python3 -m core.CLI local_up
# o directamente:
docker compose -f docker-compose.dev.yml up -d --build --wait
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest -v
```

## Mapa de correcciones por archivo

| Archivo | Puntos de la revisión corregidos |
|---|---|
| `core/config.py` | 6.2 (sin mkdir al importar), 8.1 (URL.create), 1.9 (config centralizada) |
| `core/dominio_utils.py` | 1.9 (fullmatch, minúsculas, punycode) |
| `core/red_utils.py` | 5.2 (filtro SSRF) |
| `core/subprocess_utils.py` | 2.5 (run_cmd centralizado, sin doble-kill) |
| `core/logging_config.py` | 8.2 (logging centralizado) |
| `core/Sql_Data.py` | 6.5 (JSONB, índices, updated_at), 4.2 (UpsertMany) |
| `core/redis_.py` | 3.7 (retry nativo, sin reconnect manual) |
| `core/temporal_client_factory.py` | 2.3 (sin close() inexistente) |
| `core/CLI.py` | 1.10 (--dev en todos los comandos), 9.9 (sin core.config) |
| `app/socket_run.py` | 1.7, 2.4, 3.4, 5.7, 5.8, 5.9 |
| `app/start.py` | 2.1 (supervisor con done_callback), 6.2, 6.6 |
| `app/main.py` | 2.1 (health real), 5.3 (docs deshabilitados) |
| `temp_workflows/ReconWorkflow_.py` | 1.2 (sin uuid4, referencia por nombre) |
| `temp_workflows/activity.py` | 1.1 (heartbeat), 4.3 (resumen, no estado completo) |
| `temp_workflows/Workflow_.py` | **3.1** (ACK al iniciar, el fix central), 2.2, 2.3, 2.6, 3.3, 3.6 |
| `temp_workflows/create_temporal_client.py` | 6.6 (sin event innecesario) |
| `graph/graph_config.py` | 1.13 (guardia real, edge combinado), 2.7 (log una sola vez) |
| `tools/_amass.py` | 2.5, 3.5, 3.8 |
| `tools/_resolver_dns.py` | 4.5, 5.2 |
| `tools/_nmap.py` | **1.3** (nmaprun), 1.4 (zip correcto), 1.11, 3.3, **4.1** (por IP única) |
| `tools/_nuclei.py` | **1.5** (sin hallazgos ≠ fallo), 1.6 (host exacto), 2.6, 3.3, 4.2, 4.4 |
| `tools/_filtro.py` | 1.3, 1.12, 4.2, **9.1** (escritura atómica) |
| `Dockerfile` | 9.1 (permisos /downloads), 4.4 (plantillas nuclei en build), 5.11 |
| `docker-compose.yml` / `.dev.yml` | 5.4, 5.6, 9.4, 9.6, 9.7, 9.8 |
| `nginx/templates/*.conf.template` | 1.7, 5.3, 5.5 (comentario), 9.3 |
| `postgres-init/init-databases.sh` | 9.2 (--dbname) |
| `.github/workflows/ci-cd.yml` | 8.5, 5.11, 9.5 |
| `tests/*` | 7.4 |

## Pendiente de mayor alcance (no bloqueante, documentado conscientemente)

- **Punto 6.1** (actividades separadas por etapa en vez de una actividad
  monolítica): no se aplicó en esta entrega porque implica reescribir
  `ReconWorkflow` para orquestar `amass_activity`, `resolver_dns_activity`,
  `nmap_activity`, `nuclei_activity` y `filtro_activity` por separado, y
  registrar cada una en el worker — es el cambio de mayor alcance de toda
  la revisión y conviene hacerlo en un PR propio, revisado aparte.
- **Punto 7.1** (convención de nombres PascalCase → snake_case en todo el
  proyecto): se dejó fuera del `select` de ruff a propósito (ver
  `pyproject.toml`) porque tocar `Class_Start`, `Class_workflow`,
  `Sql_Data.py`, etc. implica actualizar imports en decenas de archivos;
  se referencia explícitamente para no mezclarlo con la corrección de bugs.
- **Punto 5.6** (`read_only: true` en el contenedor `app`): se dejó en
  `false` porque la app escribe en `/downloads` y archivos temporales;
  activarlo requiere declarar esos paths como volúmenes/tmpfs aparte.
