from pathlib import Path
import os
from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv(Path(__file__).resolve().parent.parent / ".env")  # raíz del repo, no core/


def get_env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Falta la variable de entorno requerida: {name}")
    return value


SOCKET_AUTH_TOKEN = get_env("SOCKET_AUTH_TOKEN")

# Directorio de salidas: la creación del directorio (mkdir) se hace en app/start.py
# en start_up(), NO aquí al importar — config.py no debe tener efectos secundarios de I/O.
DOWNLOADS_DIR = Path(get_env("DOWNLOADS_DIR", "/downloads"))

DEV_COMPOSE = Path(get_env("DEV_COMPOSE_PATH", "docker-compose.dev.yml"))

TEMPORAL_HOST = get_env("TEMPORAL_HOST")
TEMPORAL_NAMESPACE = get_env("TEMPORAL_NAMESPACE")
TASK_QUEUE = get_env("TASK_QUEUE")

POSTGRES_USER = get_env("POSTGRES_USER")
POSTGRES_PASSWORD = get_env("POSTGRES_PASSWORD")
POSTGRES_HOST = get_env("POSTGRES_HOST", "postgres")
POSTGRES_PORT = int(get_env("POSTGRES_PORT", "5432"))
POSTGRES_DB = get_env("POSTGRES_DB", "proyect_framework")

REDIS_PASSWORD = get_env("REDIS_PASSWORD")

SQL_ECHO = get_env("SQL_ECHO", "False").lower() == "true"

MAX_WORKERS = int(get_env("MAX_WORKERS"))
WORKFLOW_CONCURRENCY = int(get_env("WORKFLOW_CONCURRENCY"))
MAX_OVERFLOWS = int(get_env("MAX_OVERFLOWS"))

SERVER_HOST = get_env("SERVER_HOST")
SERVER_PORT = int(get_env("SERVER_PORT"))
SOCKET_TIMEOUT = int(get_env("SOCKET_TIMEOUT"))
SOCKET_TOTAL_TIMEOUT = int(get_env("SOCKET_TOTAL_TIMEOUT", "15"))

TIMEOUT_CIERRE_CONEXIONES = float(get_env("TIMEOUT_CIERRE_CONEXIONES"))

SEMAFORO = int(get_env("SEMAFORO"))

NMAP_TIMEOUT = int(get_env("NMAP_TIMEOUT"))
NUCLEI_TIMEOUT = int(get_env("NUCLEI_TIMEOUT"))
AMASS_TIMEOUT = int(get_env("AMASS_TIMEOUT", "1300"))

MAX_MESSAGE_SIZE = int(get_env("MAX_MESSAGE_SIZE", "256"))

REDIS_HOST = get_env("REDIS_HOST")
REDIS_PORT = int(get_env("REDIS_PORT"))
REDIS_DB = int(get_env("REDIS_DB"))
REDIS_MAX_CONNECTIONS = int(get_env("REDIS_MAX_CONNECTIONS"))

PATH_AMASS = get_env("PATH_AMASS")
PATH_NMAP = get_env("PATH_NMAP")
PATH_NUCLEI = get_env("PATH_NUCLEI")

DOMINIO_PROHIBIDO = [
    "localhost",
    "example.com",
    "example.org",
    "example.net",
]

# Allowlist de dominios autorizados para escanear (punto 5.8).
# Lista separada por comas en la variable de entorno DOMINIOS_AUTORIZADOS.
_dominios_autorizados_raw = os.getenv("DOMINIOS_AUTORIZADOS", "")
DOMINIOS_AUTORIZADOS = {
    d.strip().lower() for d in _dominios_autorizados_raw.split(",") if d.strip()
}

DB_URL = URL.create(
    "postgresql+asyncpg",
    username=POSTGRES_USER,
    password=POSTGRES_PASSWORD,
    host=POSTGRES_HOST,
    port=POSTGRES_PORT,
    database=POSTGRES_DB,
)

MAX_CONEXIONES_POR_IP = int(get_env("MAX_CONEXIONES_POR_IP"))

LIMITE_GLOBAL_REINTENTOS = int(get_env("LIMITE_GLOBAL_REINTENTOS", "5"))

NUCLEI_DOMINIOS_POR_LOTE = int(get_env("NUCLEI_DOMINIOS_POR_LOTE", "25"))
NUCLEI_PROCESOS_SIMULTANEOS = int(get_env("NUCLEI_PROCESOS_SIMULTANEOS", "3"))
NMAP_PROCESOS_SIMULTANEOS = int(get_env("NMAP_PROCESOS_SIMULTANEOS", "10"))

REDIS_STREAM_MAXLEN = int(get_env("REDIS_STREAM_MAXLEN", "100000"))
RECLAIM_MIN_IDLE_MS = int(get_env("RECLAIM_MIN_IDLE_MS", "60000"))
RECLAIM_INTERVALO_S = int(get_env("RECLAIM_INTERVALO_S", "30"))

UPSERT_BATCH_SIZE = int(get_env("UPSERT_BATCH_SIZE", "500"))
