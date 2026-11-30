from graph.graph_init_compile import grafo_compilado
import logging
import asyncio

logger = logging.getLogger(__name__)


async def graph_ainvoke(dominio_data):
    plantilla = {
        "dominio": dominio_data,
        "subdominios": {},
        "dominio_ips": {},
        "resultado_nmap": {},
        "resultado_nuclei": {},
        "resultado_filtro": {},
    }

    try:
        resultado = await grafo_compilado.ainvoke(plantilla)
        return resultado
    except KeyError as e:
        logger.error("campo faltante en el estado, revisa el orden de los edges: %s", e)
        raise
    except asyncio.TimeoutError:
        logger.error("el pipeline para %s excedió el tiempo máximo", dominio_data)
        raise
    except asyncio.CancelledError:
        logger.info("ejecución del grafo cancelada")
        raise
    except Exception:
        logger.exception("error inesperado ejecutando el pipeline para %s", dominio_data)
        raise
