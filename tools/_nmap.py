import asyncio
import logging
from collections import defaultdict
import xmltodict
from core.Sql_Data import DB
from core.dominio_utils import dominio_seguro
from core.config import PATH_NMAP, NMAP_TIMEOUT, NMAP_PROCESOS_SIMULTANEOS
from core.subprocess_utils import run_cmd

logger = logging.getLogger(__name__)

INTENTOS = 2

# Punto 3.3: semáforo a nivel de MÓDULO, compartido por todas las invocaciones
# del proceso (no uno nuevo por cada llamada a analizer_nmap).
_SEM_NMAP = asyncio.Semaphore(NMAP_PROCESOS_SIMULTANEOS)


async def analizer_nmap(dominios_y_ip: dict) -> dict:
    """Devuelve {dominio: {ip: [puertos_abiertos]}}.

    Punto 4.1: se escanea por IP ÚNICA (no por dominio) — varios dominios que
    comparten la misma IP (CDN, balanceadores) ya no generan escaneos
    duplicados del mismo objetivo.
    """
    if not dominios_y_ip:
        raise ValueError("datos de entrada para nmap vacíos")

    # Validar dominios primero (para poder loguear cuáles se descartan),
    # luego invertir a {ip: [dominios]}.
    dominios_validos = []
    for d, ips in dominios_y_ip.items():
        if not ips:
            continue
        try:
            dominios_validos.append(dominio_seguro(d))
        except ValueError:
            logger.warning("dominio invalido descartado: %r", d)

    if not dominios_validos:
        return {}

    ip_a_dominios: dict[str, list[str]] = defaultdict(list)
    for dominio in dominios_validos:
        for ip in dominios_y_ip.get(dominio, []):
            ip_a_dominios[ip].append(dominio)

    ips_unicas = list(ip_a_dominios.keys())
    tasks = [scanner_una_ip(ip) for ip in ips_unicas]
    resultados = await asyncio.gather(*tasks, return_exceptions=True)

    dict_resultados: dict[str, dict] = defaultdict(dict)
    ips_fallidas = []
    for ip, resultado in zip(ips_unicas, resultados):
        if isinstance(resultado, Exception):
            logger.error("nmap falló para ip %s: %s", ip, resultado)
            ips_fallidas.append(ip)
            continue
        for dominio in ip_a_dominios[ip]:
            dict_resultados[dominio][ip] = resultado

    for ip in ips_fallidas:
        for dominio in ip_a_dominios[ip]:
            try:
                await DB.insert_dead_letter(f"nmap falló para ip {ip} del dominio {dominio}", 1, dominio)
            except Exception:
                logger.exception("no se pudo guardar dead letter para %r", dominio)

    if not dict_resultados:
        raise RuntimeError("nmap falló para todos los dominios")

    return dict(dict_resultados)


async def scanner_una_ip(ip: str) -> list[dict]:
    """Escanea una IP única y devuelve la lista de puertos abiertos con sus
    datos de servicio. Punto 1.3: usa 'nmaprun' (raíz real del XML de nmap,
    no 'nmap' como tenía el código original, que siempre fallaba).
    Punto 1.11: -Pn (no descarta hosts sin respuesta a ping), -sV (detecta
    servicio/versión, sin esto 'tecnologia' siempre sería None).
    """
    ultimo_error = None

    async with _SEM_NMAP:
        for intento in range(1, INTENTOS + 1):
            try:
                rc, out, err = await run_cmd(
                    PATH_NMAP, "-Pn", "-sV", "--top-ports", "100",
                    "--host-timeout", "90s", "-oX", "-", "--", ip,
                    timeout=NMAP_TIMEOUT,
                )
                if rc != 0:
                    raise RuntimeError(f"nmap falló: {err.decode(errors='replace')}")

                if err:
                    logger.warning("nmap emitió advertencias para %s: %s", ip, err.decode(errors="replace"))

                data = await asyncio.to_thread(xmltodict.parse, out)
                root = data.get("nmaprun")
                if not root:
                    raise ValueError(f"XML sin estructura 'nmaprun' válida para {ip}")

                hosts = root.get("host") or []
                if isinstance(hosts, dict):
                    hosts = [hosts]

                data_puertos = []
                for host in hosts:
                    puertos_raw = ((host.get("ports") or {}).get("port")) or []
                    if isinstance(puertos_raw, dict):
                        puertos_raw = [puertos_raw]

                    for port in puertos_raw:
                        if not port:
                            continue
                        estado = (port.get("state") or {}).get("@state")
                        if estado != "open":
                            continue
                        service = port.get("service") or {}
                        data_puertos.append({
                            "puerto": port.get("@portid"),
                            "protocolo": port.get("@protocol"),
                            "servicio": service.get("@name"),
                            "tecnologia": service.get("@product"),
                        })

                return data_puertos  # éxito: sale de la función, no reintenta más

            except (asyncio.TimeoutError, TimeoutError) as e:
                ultimo_error = e
                logger.warning("timeout escaneando %s (intento %d/%d)", ip, intento, INTENTOS)
            except (RuntimeError, ValueError) as e:
                ultimo_error = e
                logger.warning("fallo escaneando %s (intento %d/%d): %s", ip, intento, INTENTOS, e)

            if intento < INTENTOS:
                await asyncio.sleep(2 * intento)

    raise RuntimeError(f"nmap falló tras {INTENTOS} intentos para {ip}: {ultimo_error}")
