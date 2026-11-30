import re

# fullmatch en vez de match+$ (evita que un '\n' final pase la validación en Python).
# Normaliza a minúsculas antes de validar. Acepta TLD punycode (xn--...).
PATRON_DOMINIO = re.compile(
    r'^(?!-)[a-z0-9-]{1,63}(?<!-)(\.[a-z0-9-]{1,63}(?<!-))*'
    r'\.([a-z]{2,63}|xn--[a-z0-9-]{1,59})$'
)


def dominio_seguro(dominio: str) -> str:
    """Normaliza y revalida el dominio antes de usarlo en filesystem/subprocess.
    Devuelve el dominio normalizado (minúsculas, sin espacios).
    Lanza ValueError si no cumple el formato esperado.

    IMPORTANTE: siempre usar el valor DEVUELTO por esta función (normalizado),
    no el original, para que workflow_id, claves de Redis y nombres de
    archivo sean consistentes entre mayúsculas/minúsculas.
    """
    d = (dominio or "").strip().lower()
    if not d or len(d) > 253 or not PATRON_DOMINIO.fullmatch(d):
        raise ValueError(f"dominio no válido para uso en filesystem/subprocess: {dominio!r}")
    return d
