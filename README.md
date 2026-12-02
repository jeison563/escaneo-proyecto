# Proyecto de reconocimiento — guía de uso

## 1. Requisitos antes de empezar

- Docker y Docker Compose instalados en la VM.
- El repositorio clonado:
  ```bash
  git clone https://github.com/TU_USUARIO/TU_REPOSITORIO.git
  cd TU_REPOSITORIO
  ```
- Un archivo `.env` creado a partir de `.env.example`, con tus propios secretos:
  ```bash
  cp .env.example .env
  python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # corre 3 veces
  nano .env
  ```
  Como mínimo, completa: `SOCKET_AUTH_TOKEN`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`,
  y pon `ALLOWED_INGEST_IP=127.0.0.1` si vas a probar desde la misma VM.

- El archivo de autenticación de la UI de Temporal:
  ```bash
  sudo apt install -y apache2-utils
  htpasswd -c nginx/.htpasswd admin
  ```

---

## 2. Levantar el sistema (modo test/desarrollo)

```bash
docker compose -f docker-compose.dev.yml up -d --build --wait
```

Verificar que todo está sano:
```bash
docker compose -f docker-compose.dev.yml ps
```
Deberías ver `nginx`, `app`, `postgres`, `redis`, `temporal` y `temporal-ui` en estado
`Up` / `healthy`.

Ver logs en vivo (útil para depurar):
```bash
docker compose -f docker-compose.dev.yml logs -f app
```

---

## 3. Mandar un dominio a escanear

Crea `enviar_dominio.py` en la raíz del proyecto:

```python
import socket, sys

TOKEN = b"PON_AQUI_TU_SOCKET_AUTH_TOKEN"   # el mismo valor exacto que en .env
dominio = sys.argv[1].encode() if len(sys.argv) > 1 else b"ejemplo.com"

sock = socket.create_connection(("localhost", 9000))
sock.sendall(TOKEN)
sock.sendall(f"{len(dominio):08d}".encode())
sock.sendall(dominio)
print(sock.recv(1024).decode())
sock.close()
```

Y ejecútalo:
```bash
python3 enviar_dominio.py tudominio-autorizado.com
```

Respuesta esperada:
```
dominio recibido correctamente: tudominio-autorizado.com
```

> **Importante:** solo escanea dominios que seas dueño o tengas autorización
> explícita de escanear. Puedes restringir qué dominios se aceptan con la
> variable `DOMINIOS_AUTORIZADOS` en el `.env` (separados por comas).
> Para pruebas sin un dominio propio, `scanme.nmap.org` es un dominio público
> pensado específicamente para practicar escaneos de forma legal.

---

## 4. Ver el progreso y el resultado

**UI de Temporal** (progreso del workflow en vivo):
```
http://localhost/temporal/
```
(usuario/contraseña: los que creaste con `htpasswd`)

**Resultado como JSON, formateado:**
```bash
docker compose -f docker-compose.dev.yml exec app cat /downloads/tudominio.json | python3 -m json.tool
```

**Resultado en Postgres:**
```bash
docker compose -f docker-compose.dev.yml exec postgres \
  psql -U app_user -d proyect_framework -c "SELECT domain, updated_at FROM salida_final_dominio;"
```

---

## 5. Comandos útiles del día a día

| Quiero... | Comando |
|---|---|
| Ver qué está corriendo | `docker compose -f docker-compose.dev.yml ps` |
| Ver logs de un servicio | `docker compose -f docker-compose.dev.yml logs -f app` |
| Ver uso de CPU/memoria | `docker stats` |
| Entrar a un contenedor | `docker compose -f docker-compose.dev.yml exec app bash` |
| Ver la config ya resuelta | `docker compose -f docker-compose.dev.yml config` |
| Reiniciar solo un servicio | `docker compose -f docker-compose.dev.yml up -d nginx` |
| Reconstruir tras cambiar el Dockerfile | `docker compose -f docker-compose.dev.yml up -d --build app` |
| Apagar todo | `docker compose -f docker-compose.dev.yml down` |
| Apagar y borrar datos (Postgres/Redis) | `docker compose -f docker-compose.dev.yml down -v` |

---

## 6. Flujo para subir cambios a GitHub (desde tu PC)

```bash
cd TU_REPOSITORIO              # en tu PC
git status                     # revisa qué archivos cambiaron
git add .                      # o el archivo específico: git add Dockerfile
git commit -m "describe aquí qué arreglaste o agregaste"
git push origin main
```

Si `git push` falla con `rejected` o `non-fast-forward` (porque hay cambios en
GitHub que tu PC no tiene):
```bash
git pull origin main --rebase
git push origin main
```

**Antes de confirmar el `push`, verifica que no vayas a subir secretos:**
```bash
git status
```
Si ves `.env` listado para subir, **detente** — ese archivo nunca debe subirse
(el `.gitignore` ya lo excluye; si aparece es señal de que algo está mal).

---

## 7. Flujo para actualizar la VM con los cambios subidos

```bash
cd TU_REPOSITORIO              # en la VM
git pull origin main
```

Luego, según qué haya cambiado:

| Si cambiaste... | Comando adicional necesario |
|---|---|
| Solo código Python (`app/`, `tools/`, etc.) | `docker compose -f docker-compose.dev.yml up -d --build app` |
| El `Dockerfile` | `docker compose -f docker-compose.dev.yml up -d --build app` |
| `docker-compose.dev.yml` o `.env` | `docker compose -f docker-compose.dev.yml up -d` (sin `--build`) |
| Archivos de `nginx/` | `docker compose -f docker-compose.dev.yml up -d nginx` |
| Un script suelto (ej. `enviar_dominio.py`) | Nada — solo ejecútalo, no necesita rebuild |

Verifica el resultado:
```bash
docker compose -f docker-compose.dev.yml ps
docker compose -f docker-compose.dev.yml logs -f app
```

---

## 8. Problemas ya resueltos (por si reaparecen)

- **`ModuleNotFoundError: No module named 'uvicorn'`** → falta `PYTHONPATH` en
  el `Dockerfile`, en la etapa `runtime`. Revisa que exista:
  ```dockerfile
  ENV PYTHONPATH="/home/app/.local/lib/python3.12/site-packages" \
      HOME="/home/app"
  ```

- **`FATAL: database "app_user" does not exist`** (en logs de postgres) →
  falta `-d` en el healthcheck. Debe decir:
  ```yaml
  test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
  ```

- **`nginx: [emerg] invalid parameter "${ALLOWED_INGEST_IP}"`** → el
  `entrypoint` del servicio `nginx` en `docker-compose.dev.yml` debe apuntar
  al script externo, no definir el `envsubst` inline en el YAML:
  ```yaml
  entrypoint: ["/bin/sh", "/entrypoint.sh"]
  ```

- **`curl: (22) ... 404`** al descargar amass en el build → el release de
  amass usa `.tar.gz`, no `.zip`. Revisa que el `Dockerfile` use
  `amass_linux_amd64.tar.gz` y `tar -xzf` en vez de `unzip`.

---

## 9. Qué hace el sistema (resumen)

Recibe un dominio por un socket TCP propio (puerto 9000, con token de
autenticación), lo encola en Redis, y arranca un workflow de Temporal que
ejecuta: **amass** (subdominios) → **resolver DNS** → **nmap** (puertos) y
**nuclei** (vulnerabilidades) en paralelo → **filtro** (cruza resultados,
detecta paneles de login). El resultado queda en Postgres y como JSON en
`/downloads`. Todo corre detrás de nginx, con la UI de Temporal disponible
para ver el progreso de cada escaneo.
