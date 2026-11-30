from urllib.parse import urlparse
import logging
import os
import json
import aiofiles
from core.Sql_Data import Salida_final, DB
from core.config import DOWNLOADS_DIR, UPSERT_BATCH_SIZE

logger = logging.getLogger(__name__)

# Punto 1.12: se retira "cms" (demasiado genérico: cualquier detección de CMS
# marcaba falsamente como "login").
TAGS_LOGIN = {"panel", "login", "admin"}
EXTENSIONES_LOGIN = (".php", ".asp", ".aspx", ".jsp", ".cgi")
SEGMENTOS_LOGIN = ["login", "admin", "xmlrpc", "signin", "wp-admin", "cpanel", "portal", "manage"]


def _dividir_en_lotes(lista, tamano):
    for i in range(0, len(lista), tamano):
        yield lista[i:i + tamano]


def _coincide_segmento(path: str, segmentos: list[str]) -> bool:
    """Coincidencia por segmento COMPLETO del path (no subcadena), para
    evitar falsos positivos como '/wp-adminx/' contra 'wp-admin'."""
    partes = [p for p in path.split("/") if p]
    return any(seg in partes for seg in segmentos)


async def analizer_filtro(
    resultado_nmap: dict, resultado_nuclei: dict, dominios: dict, dominio_principal: str
) -> dict:
    formato_dict = {}

    for d in dominios.keys():
        formato_dict[d] = {
            "hosts": [],
            "url_login": [],
            "descriptions": [],
        }

        # --- nmap: estructura plana {ip: [puertos]} (punto 1.3) ---
        try:
            nmap_por_ip = resultado_nmap.get(d) or {}
            if not nmap_por_ip:
                logger.info("datos nmap de %r vacios", d)

            for ip, data_puertos in nmap_por_ip.items():
                formato_dict[d]["hosts"].append({"ip": ip, "data": data_puertos})

        except (AttributeError, TypeError, KeyError, IndexError) as e:
            logger.warning("error procesando IP de %r: %s", d, e)
        except Exception:
            logger.exception("error inesperado procesando nmap de %r", d)

        # --- nuclei ---
        try:
            nuclei_data = resultado_nuclei.get(d) or []
            if isinstance(nuclei_data, dict):
                nuclei_data = [nuclei_data]
            elif not isinstance(nuclei_data, list):
                logger.warning("formato de nuclei inesperado en %r: %r", d, nuclei_data)
                nuclei_data = []

            # Punto 1.12: acumular y deduplicar UNA sola vez, fuera del bucle
            # (antes se reconstruía dentro de cada iteración, O(n^2)).
            descriptions = []
            for item in nuclei_data:
                if not isinstance(item, dict):
                    logger.warning("item de nuclei inválido en %r", d)
                    continue
                desc = (item.get("info") or {}).get("description")
                if desc:
                    descriptions.append(desc)
            formato_dict[d]["descriptions"] = list(dict.fromkeys(descriptions))

            url_logins = []
            for item in nuclei_data:
                if not isinstance(item, dict):
                    logger.warning("item de nuclei inválido en %r", d)
                    continue

                url = item.get("matched-at")
                tags_raw = (item.get("info") or {}).get("tags", "")
                tags = set(t.strip() for t in tags_raw.split(",")) if tags_raw else set()

                if not url:
                    continue

                path = urlparse(url).path.lower()
                coincide_por_tag = bool(tags & TAGS_LOGIN)
                coincide_por_patron = (
                    any(ext in path for ext in EXTENSIONES_LOGIN)
                    or _coincide_segmento(path, SEGMENTOS_LOGIN)
                )

                if coincide_por_tag or coincide_por_patron:
                    url_logins.append(url)

            formato_dict[d]["url_login"] = list(dict.fromkeys(url_logins))

        except (AttributeError, TypeError, KeyError, IndexError) as e:
            logger.warning("error procesando %r: %s", d, e)
        except Exception:
            logger.exception("error inesperado procesando nuclei de %r", d)

    # Punto 4.2: UPSERT por lotes en vez de uno por dominio.
    items = [{"domain": d, "result": v} for d, v in formato_dict.items()]
    for lote in _dividir_en_lotes(items, UPSERT_BATCH_SIZE):
        try:
            await DB.UpsertMany(Salida_final, lote)
        except Exception:
            logger.exception("error al guardar lote de salida_final")

    # Punto 9.1: escritura atómica (archivo temporal + os.replace) para no
    # dejar un JSON a medio escribir si el proceso muere en medio de la
    # escritura.
    nombre_archivo = f"{dominio_principal}.json"
    ruta_salida = DOWNLOADS_DIR / nombre_archivo
    ruta_tmp = ruta_salida.with_suffix(".tmp")

    async with aiofiles.open(ruta_tmp, "w", encoding="utf-8") as f:
        await f.write(json.dumps(formato_dict, ensure_ascii=False, indent=4))
    os.replace(ruta_tmp, ruta_salida)

    return formato_dict
