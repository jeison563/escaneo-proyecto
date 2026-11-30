import redis.asyncio as redis
from redis.asyncio import BlockingConnectionPool
from redis.retry import Retry
from redis.backoff import ExponentialBackoff
import redis.exceptions as redis_exceptions
import logging
from core.config import REDIS_HOST, REDIS_PORT, REDIS_DB, REDIS_PASSWORD, REDIS_MAX_CONNECTIONS


class Class_Redis:
    def __init__(self):
        self.pool = None
        self.r_connect = None
        self.logger = logging.getLogger(__name__)

    async def connect(self):
        self.pool = BlockingConnectionPool(
            host=REDIS_HOST,
            password=REDIS_PASSWORD,
            port=REDIS_PORT,
            db=REDIS_DB,
            decode_responses=True,
            max_connections=REDIS_MAX_CONNECTIONS,
            timeout=10,
            health_check_interval=30,
            socket_keepalive=True,
            retry=Retry(ExponentialBackoff(base=0.5, cap=5), retries=3),
            retry_on_error=[redis_exceptions.ConnectionError, redis_exceptions.TimeoutError],
        )
        self.r_connect = redis.Redis(connection_pool=self.pool)
        await self.r_connect.ping()

    def get_client(self):
        if self.r_connect is None:
            raise RuntimeError("Redis no está conectado todavía")
        return self.r_connect

    async def close_redis(self):
        if self.r_connect is not None:
            try:
                await self.r_connect.aclose()
            except Exception:
                self.logger.exception("error al cerrar conexion del pool redis")

        if self.pool is not None:
            try:
                await self.pool.disconnect()
            except Exception:
                self.logger.exception("error al cerrar el pool de conexiones redis")

    # NOTA: se elimina reconnect() manual (punto 3.7). El cliente de redis-py
    # ya reintenta comandos individuales ante errores transitorios gracias a
    # `retry`/`retry_on_error` configurados en connect(). Reconstruir el pool
    # a mano mientras otras corutinas lo usan era una condición de carrera.


REDIS_CONNECT = Class_Redis()
