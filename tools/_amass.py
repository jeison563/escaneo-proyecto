import asyncio
import json
import logging
import tempfile
from pathlib import Path
from core.config import PATH_AMASS, AMASS_TIMEOUT
from core.dominio_utils import dominio_seguro
from core.subprocess_utils import run_cmd

logger = logging.getLogger(__name__)


async def analizer_amass(dominio_url: str) -> dict:
    dominio_url = dominio_seguro(dominio_url)

    # Punto 3.8: directorio de trabajo aislado por ejecución, para que amass
    # no comparta su base de datos interna con ejecuciones concurrentes.
    # El context manager garantiza limpieza automática aunque falle a mitad.
    with tempfile.TemporaryDirectory() as tmpdir:
        salida_json = Path(tmpdir) / f"amass_{dominio_url}.json"

        try:
            rc, out, err = await run_cmd(
                PATH_AMASS, "enum",
                "-dir", tmpdir,
                "-d", dominio_url,
                "-timeout", "20",
                "-json", str(salida_json),
                timeout=AMASS_TIMEOUT,
            )
        except (asyncio.TimeoutError, TimeoutError):
            logger.error("amass excedio el tiempo limite de python para %r", dominio_url)
            raise
        except FileNotFoundError:
            logger.error("amass no está instalado o no se encuentra en el PATH")
            raise
        except PermissionError:
            logger.error("sin permisos para ejecutar amass")
            raise
        except OSError as e:
            logger.error("error del sistema al lanzar amass: %s", e)
            raise

        if rc != 0:
            raise RuntimeError(f"error en amass {dominio_url}: {err.decode(errors='replace')}")

        subdominios_con_ip = {}
        subdominios_sin_ip = {}

        if not salida_json.exists():
            logger.error("amass no encontro nada o fallo al escribir el archivo para %r", dominio_url)
            raise FileNotFoundError(f"salida de amass no encontrada para {dominio_url}")

        contenido = await asyncio.to_thread(salida_json.read_text)
        for linea in contenido.splitlines():
            if not linea.strip():
                continue
            dato = json.loads(linea)
            nombre = dato["name"]
            direccion = dato.get("addresses", [])

            if direccion:
                ip = [addr["ip"] for addr in direccion]
                subdominios_con_ip[nombre] = ip
            else:
                subdominios_sin_ip[nombre] = []

    return {
        "con_ip": subdominios_con_ip,
        "sin_ip": subdominios_sin_ip,
    }
