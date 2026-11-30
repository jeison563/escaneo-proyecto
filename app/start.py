import logging
import asyncio
import os
import signal
from core.Sql_Data import DB
from temp_workflows.create_temporal_client import CLASS_REGISTER
from app.socket_run import Class_Socket
from core.redis_ import REDIS_CONNECT
from temp_workflows.Workflow_ import Class_workflow
from core.config import DOWNLOADS_DIR


class Class_Start:
    def __init__(self):
        self.Class_Register = CLASS_REGISTER
        self.socket_class = Class_Socket()
        self.redis = REDIS_CONNECT
        self.workflow_class = Class_workflow()
        self.logger = logging.getLogger(__name__)
        self._supervisor_task: asyncio.Task | None = None
        self._supervisor_exc: BaseException | None = None

    async def start_up(self):
        # Efecto secundario de I/O movido aquí (punto 6.2), fuera de config.py
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

        try:
            await DB.create_tables()
        except Exception:
            self.logger.exception("error creando tablas en SQL")
            raise

        try:
            await self.redis.connect()
        except Exception:
            self.logger.exception("Redis no está disponible")
            raise

        self._supervisor_task = asyncio.create_task(self._run_supervisor())
        self._supervisor_task.add_done_callback(self._on_supervisor_done)

    def _on_supervisor_done(self, task: asyncio.Task):
        # Punto 2.1: si el supervisor muere, nadie debe quedar sin enterarse.
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self._supervisor_exc = exc
            self.logger.critical("supervisor murió de forma irrecuperable: %r", exc)
            # Fuerza el apagado ordenado de uvicorn -> Docker detecta vía /health
            # y reinicia el contenedor, en vez de quedar "vivo" pero degradado.
            os.kill(os.getpid(), signal.SIGTERM)

    def healthy(self) -> bool:
        return self._supervisor_task is not None and not self._supervisor_task.done()

    async def _run_supervisor(self):
        try:
            async with asyncio.TaskGroup() as tg:
                tg.create_task(self.Class_Register.register_client())
                tg.create_task(self.socket_class.socket_server_start(self.redis))
                tg.create_task(self.workflow_class.workflow_disparador(self.redis))
        except* Exception as eg:
            for exc in eg.exceptions:
                self.logger.error("error inesperado", exc_info=(type(exc), exc, exc.__traceback__))
            raise RuntimeError("supervisor falló de forma irrecuperable") from eg.exceptions[0]

    async def shut_down(self):
        if self._supervisor_task is not None:
            self._supervisor_task.cancel()
            await asyncio.gather(self._supervisor_task, return_exceptions=True)

        try:
            await self.socket_class.stop()
        except Exception:
            self.logger.exception("error cerrando servidor de sockets")

        try:
            await DB.close()
        except Exception:
            self.logger.exception("error cerrando conexión SQL")

        try:
            await self.redis.close_redis()
        except Exception:
            self.logger.exception("error cerrando conexión Redis")
