import logging
from temporalio.client import Client
from temporalio.service import RPCError
from core.config import TEMPORAL_HOST, TEMPORAL_NAMESPACE


class TemporalClientFactory:
    def __init__(self):
        self.logger = logging.getLogger(__name__)

    async def connect(self) -> Client:
        try:
            client = await Client.connect(TEMPORAL_HOST, namespace=TEMPORAL_NAMESPACE)
            self.logger.info("Cliente conectado a Temporal en %s", TEMPORAL_HOST)
            return client
        except RPCError as e:
            self.logger.error("Temporal rechazó la conexión: %s", e)
            raise
        except ValueError as e:
            self.logger.error("TEMPORAL_HOST mal configurado: %s", e)
            raise
        except (ConnectionRefusedError, OSError) as e:
            self.logger.error("No se pudo alcanzar el host de Temporal: %s", e)
            raise
        except TimeoutError as e:
            self.logger.error("Timeout al conectar con Temporal: %s", e)
            raise
        except Exception:
            self.logger.exception("error inesperado al conectar con el cliente")
            raise

    # NOTA (punto 2.3 / 10): el SDK de temporalio no expone un close() público
    # para el cliente en las versiones actuales del paquete instalado (verificar
    # contra la versión exacta de requirements.txt). El canal gRPC subyacente se
    # libera junto con el proceso. Por eso NO se reimplementa un close() que no
    # haría nada real — evita la falsa sensación de limpieza del código original.
