"""
Punto de configuración ÚNICO de logging para toda la aplicación.
Se llama UNA sola vez, al inicio del entrypoint (ver app/main.py y core/CLI.py).
Ningún otro módulo debe llamar a logging.basicConfig().
"""
import logging.config


def configurar_logging(nivel: str = "INFO") -> None:
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {
                    "format": "%(asctime)s %(levelname)s %(name)s: %(message)s",
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "default",
                },
            },
            "root": {"level": nivel, "handlers": ["console"]},
        }
    )
