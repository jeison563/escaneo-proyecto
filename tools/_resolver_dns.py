import logging
import dns.asyncresolver
import dns.resolver
import dns.exception
import asyncio
from core.red_utils import ip_es_publica


class DNS_resolve:
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.semaforo = asyncio.Semaphore(20)
        # Punto 4.5: una sola instancia de Resolver, reutilizada (evita
        # releer /etc/resolv.conf en cada dominio).
        self.resolver = dns.asyncresolver.Resolver()
        self.resolver.timeout = 5
        self.resolver.lifetime = 10

    async def analizer_resolver_dns(self, datos_DNS: dict) -> dict:
        con_ip = datos_DNS.get("con_ip", {})
        sin_ip = datos_DNS.get("sin_ip", {})
        dict_final = {}
        lista_dominios_sin_ip = []

        if not con_ip and not sin_ip:
            self.logger.error("no se encontraron datos en los resultados de amass")
            raise ValueError("resultados de amass sin datos")

        for tipo, dict_dominios in datos_DNS.items():
            for dominio, ips in dict_dominios.items():
                # Punto 5.2 (SSRF): filtrar también las IPs que ya vienen de amass.
                ips_publicas = [ip for ip in ips if ip_es_publica(ip)]
                if ips_publicas:
                    dict_final[dominio] = ips_publicas
                else:
                    lista_dominios_sin_ip.append(dominio)

        tareas = [self.resolver_dominio(dominio) for dominio in lista_dominios_sin_ip]
        resultado = await asyncio.gather(*tareas)

        for tupla in resultado:
            if not tupla:
                continue
            sub, ips = tupla
            if ips:
                dict_final[sub] = ips

        return dict_final

    async def resolver_dominio(self, dominio: str) -> tuple[str, list[str]] | None:
        async with self.semaforo:
            try:
                respuesta = await self.resolver.resolve(dominio, "A")
                # Punto 5.2 (SSRF): filtrar IPs privadas/internas resueltas por DNS.
                ips_publicas = [str(ip) for ip in respuesta if ip_es_publica(str(ip))]
                if len(ips_publicas) < len(list(respuesta)):
                    self.logger.warning("descartadas IPs privadas/internas para %s", dominio)
                if not ips_publicas:
                    return None
                return dominio, ips_publicas
            except dns.resolver.NXDOMAIN:
                self.logger.info("%s no existe (NXDOMAIN)", dominio)
                return None
            except dns.resolver.NoAnswer:
                self.logger.info("%s no tiene registro A", dominio)
                return None
            except dns.resolver.LifetimeTimeout:
                self.logger.warning("timeout resolviendo %s", dominio)
                return None
            except dns.exception.DNSException as e:
                self.logger.warning("error DNS para %s: %s", dominio, e)
                return None
