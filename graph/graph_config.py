from langgraph.graph import StateGraph, END
from typing import TypedDict
import logging
from tools._amass import analizer_amass
from tools._resolver_dns import DNS_resolve
from tools._nmap import analizer_nmap
from tools._nuclei import analizer_nuclei
from tools._filtro import analizer_filtro

resolver = DNS_resolve()
logger = logging.getLogger(__name__)


class SubdominiosState(TypedDict):
    con_ip: dict[str, list[str]]
    sin_ip: dict[str, list[str]]


class State(TypedDict):
    dominio: str
    subdominios: SubdominiosState
    dominio_ips: dict[str, list[str]]
    resultado_nmap: dict[str, dict]
    resultado_nuclei: dict[str, dict]
    resultado_filtro: dict[str, dict]


class PartialState(TypedDict, total=False):
    subdominios: SubdominiosState
    dominio_ips: dict[str, list[str]]
    resultado_nmap: dict[str, dict]
    resultado_nuclei: dict[str, dict]
    resultado_filtro: dict[str, dict]


# NOTA (punto 2.7): los nodos ya NO hacen logger.exception() en cada capa —
# solo añaden contexto con `raise ... from e` y relanzan. El único punto que
# registra el traceback completo es la actividad de Temporal (el borde
# exterior real, donde se decide reintentar o no). Esto evita que el mismo
# error aparezca repetido 4-5 veces en los logs.

async def amass(state: State) -> PartialState:
    dominio = state.get("dominio", "desconocido")
    try:
        resultado = await analizer_amass(dominio)
        return {"subdominios": resultado}
    except Exception as e:
        raise RuntimeError(f"fallo en etapa amass para {dominio}") from e


async def resolver_dns(state: State) -> PartialState:
    dominio = state.get("dominio", "desconocido")
    try:
        resultado = await resolver.analizer_resolver_dns(state["subdominios"])
        return {"dominio_ips": resultado}
    except Exception as e:
        raise RuntimeError(f"fallo en etapa resolver_dns para {dominio}") from e


async def nmap(state: State) -> PartialState:
    dominio = state.get("dominio", "desconocido")
    try:
        resultado = await analizer_nmap(state["dominio_ips"])
        return {"resultado_nmap": resultado}
    except Exception as e:
        raise RuntimeError(f"fallo en etapa nmap para {dominio}") from e


async def nuclei(state: State) -> PartialState:
    dominio = state.get("dominio", "desconocido")
    try:
        resultado = await analizer_nuclei(state["dominio_ips"])
        return {"resultado_nuclei": resultado}
    except Exception as e:
        raise RuntimeError(f"fallo en etapa nuclei para {dominio}") from e


async def filtro(state: State) -> PartialState:
    dominio = state.get("dominio", "desconocido")
    try:
        resultados_nmap = state.get("resultado_nmap") or {}
        resultados_nuclei = state.get("resultado_nuclei") or {}
        dominios = state.get("dominio_ips") or {}

        # Punto 1.13: guardia real — el estado inicial ya trae {} por defecto,
        # así que "is None" nunca se cumplía. Se comprueba falsedad real.
        if not resultados_nmap and not resultados_nuclei:
            logger.warning("filtro llamado sin datos de nmap ni nuclei para: %s", dominio)
            raise ValueError(f"faltan resultados de nmap/nuclei para completar filtro en {dominio}")

        resultado = await analizer_filtro(resultados_nmap, resultados_nuclei, dominios, dominio)
        return {"resultado_filtro": resultado}
    except Exception as e:
        raise RuntimeError(f"fallo en etapa filtro para {dominio}") from e


def config_grafo():
    grafo = StateGraph(State)

    grafo.add_node("amass", amass)
    grafo.add_node("resolver_dns", resolver_dns)
    grafo.add_node("nmap", nmap)
    grafo.add_node("nuclei", nuclei)
    grafo.add_node("filtro", filtro)

    grafo.set_entry_point("amass")

    grafo.add_edge("amass", "resolver_dns")
    grafo.add_edge("resolver_dns", "nmap")
    grafo.add_edge("resolver_dns", "nuclei")
    # Punto 1.13: edge combinado explícito — LangGraph espera a AMBOS nodos
    # antes de continuar a "filtro", en vez de depender implícitamente de que
    # ambos terminen en el mismo superstep.
    grafo.add_edge(["nmap", "nuclei"], "filtro")
    grafo.add_edge("filtro", END)

    try:
        return grafo.compile()
    except Exception:
        logger.critical("no se pudo compilar el grafo")
        raise
