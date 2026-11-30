import asyncio
import logging
import json
import tempfile
import uuid
from pathlib import Path
from collections import defaultdict
from urllib.parse import urlparse
from core.Sql_Data import DB, Nuclei
from core.dominio_utils import dominio_seguro
from core.config import (
    PATH_NUCLEI, NUCLEI_TIMEOUT, NUCLEI_DOMINIOS_POR_LOTE,
    NUCLEI_PROCESOS_SIMULTANEOS, UPSERT_BATCH_SIZE,
)
from core.subprocess_utils import run_cmd

logger = logging.getLogger(__name__)

# Punto 3.3: semáforo a nivel de módulo, compartido por todas las llamadas.
_SEM_NUCLEI = asyncio.Semaphore(NUCLEI_PROCESOS_SIMULTANEOS)


def _dividir_en_lotes(lista, tamano):
    for i in range(0, len(lista), tamano):
        yield lista[i:i + tamano]


async def analizer_nuclei(dominio_ips: dict) -> dict:
    if not dominio_ips:
        logger.warning("entrada con datos vacios")
        raise ValueError("datos recibidos por resolver_dns vacios")

    dominios = list(dominio_ips.keys())
    lotes = list(_dividir_en_lotes(dominios, NUCLEI_DOMINIOS_POR_LOTE))

    resultados_lotes = await asyncio.gather(
        *(_escanear_lote(lote) for lote in lotes),
        return_exceptions=True,
    )

    dict_final = {}
    fallidos = 0
    for lote, resultado in zip(lotes, resultados_lotes):
        if isinstance(resultado, Exception):
            fallidos += 1
            logger.error("lote de nuclei falló: %s", resultado)
            # Punto 2.6: proteger CADA inserción individualmente, para que un
            # fallo de BD en un dominio no aborte el resto del bucle.
            for dominio in lote:
                try:
                    await DB.insert_dead_letter(f"nuclei falló para {dominio} (lote)", 1, dominio)
                except Exception:
                    logger.exception("no se pudo guardar dead letter para %r", dominio)
            continue
        for dominio, hallazgos in resultado.items():
            dict_final[dominio] = hallazgos

    # Punto 4.2: un solo UPSERT por lote de hasta UPSERT_BATCH_SIZE registros,
    # en vez de un await por dominio.
    items = [{"domain": d, "result": h} for d, h in dict_final.items()]
    for lote_items in _dividir_en_lotes(items, UPSERT_BATCH_SIZE):
        try:
            await DB.UpsertMany(Nuclei, lote_items)
        except Exception:
            logger.exception("error al guardar lote de resultados de nuclei")

    # Punto 1.5: "sin hallazgos" (dict_final vacío) es un resultado VÁLIDO
    # (hosts bien configurados, sin vulnerabilidades). Solo es un fallo real
    # si TODOS los lotes terminaron en excepción.
    if lotes and fallidos == len(lotes):
        raise RuntimeError("nuclei falló para todos los lotes")

    return dict_final


def _host_de(url: str) -> str | None:
    parsed = urlparse(url if "://" in url else f"//{url}")
    return parsed.hostname


async def _escanear_lote(dominios_lote: list[str]) -> dict:
    """Un solo proceso nuclei para varios dominios a la vez, usando -l."""
    dominios_validos = []
    for d in dominios_lote:
        try:
            dominios_validos.append(dominio_seguro(d))
        except ValueError:
            logger.warning("dominio invalido descartado: %r", d)

    if not dominios_validos:
        return {}

    dominios_validos_set = set(dominios_validos)
    urls = [
        d if d.startswith(("http://", "https://")) else f"https://{d}"
        for d in dominios_validos
    ]

    lote_id = uuid.uuid4().hex[:8]

    with tempfile.TemporaryDirectory() as tmpdir:
        lista_urls_path = Path(tmpdir) / f"nuclei_urls_{lote_id}.txt"
        salida_path = Path(tmpdir) / f"nuclei_out_{lote_id}.json"

        lista_urls_path.write_text("\n".join(urls))

        async with _SEM_NUCLEI:
            rc, out, err = await run_cmd(
                PATH_NUCLEI, "-l", str(lista_urls_path),
                "-jsonl", "-o", str(salida_path),
                "-rate-limit", "50",
                "-severity", "low,medium,high,critical",
                "-silent",
                "-disable-update-check",
                timeout=NUCLEI_TIMEOUT,
            )

        if rc != 0:
            raise RuntimeError(f"nuclei falló en lote: {err.decode(errors='replace')}")

        if not salida_path.exists():
            return {}  # lote sin hallazgos es válido, no es error

        contenido = await asyncio.to_thread(salida_path.read_text)
        contenido = contenido.strip()
        if not contenido:
            return {}

        # -jsonl escribe un objeto JSON por línea.
        items = []
        for linea in contenido.splitlines():
            if linea.strip():
                items.append(await asyncio.to_thread(json.loads, linea))

        resultado_por_dominio = defaultdict(list)
        for item in items:
            url_encontrada = item.get("matched-at") or item.get("host") or ""
            # Punto 1.6: atribuir por HOST EXACTO, no por prefijo de cadena
            # (evitaba el falso-match de "example.com.au" contra "example.com").
            host = _host_de(url_encontrada)
            if host in dominios_validos_set:
                resultado_por_dominio[host].append(item)

        return dict(resultado_por_dominio)
