import asyncio
import logging
from temporalio import activity
from graph.graph_start import graph_ainvoke

logger = logging.getLogger(__name__)


async def _latido():
    """Heartbeat periódico mientras dura graph_ainvoke (punto 1.1).
    Sin esto, Temporal marca la actividad como fallida a los `heartbeat_timeout`
    segundos, aunque el escaneo siga perfectamente vivo.
    """
    while True:
        activity.heartbeat()
        await asyncio.sleep(10)


@activity.defn
async def sample_activity(dominio_data: str) -> dict:
    hb_task = asyncio.create_task(_latido())
    try:
        resultado = await graph_ainvoke(dominio_data)
        # Punto 4.3: no devolver el estado completo (XML/hallazgos crudos) como
        # resultado del workflow — Temporal graba esto en su historial de
        # eventos, que tiene un límite de tamaño de payload. Los datos
        # completos ya se persisten en Postgres dentro del propio pipeline
        # (ver tools/_filtro.py y tools/_nuclei.py); aquí solo se devuelve
        # un resumen ligero.
        resultado_filtro = resultado.get("resultado_filtro", {}) or {}
        resultado_nuclei = resultado.get("resultado_nuclei", {}) or {}
        return {
            "dominio": dominio_data,
            "hosts_encontrados": sum(
                len(v.get("hosts", [])) for v in resultado_filtro.values()
            ) if isinstance(resultado_filtro, dict) else 0,
            "hallazgos_totales": sum(len(v) for v in resultado_nuclei.values()),
        }
    except Exception:
        logger.exception("error con graph_start para %s", dominio_data)
        raise
    finally:
        hb_task.cancel()
        await asyncio.gather(hb_task, return_exceptions=True)
