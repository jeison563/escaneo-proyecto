import ipaddress


def ip_es_publica(ip: str) -> bool:
    """Devuelve True solo si la IP es pública y enrutable en Internet.
    Bloquea IPs privadas, loopback, link-local y multicast para prevenir
    SSRF contra la red interna (Postgres, Redis, Temporal en la red 'internal').
    """
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_global and not (
        addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast
    )
