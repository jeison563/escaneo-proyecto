from temporalio.worker import Worker
from temporalio.service import RPCError
from core.config import TASK_QUEUE, WORKFLOW_CONCURRENCY
from core.temporal_client_factory import TemporalClientFactory
from temp_workflows.ReconWorkflow_ import ReconWorkflow
from temp_workflows.activity import sample_activity
import logging
import asyncio


class Class_Register:
    def __init__(self):
        self.client = None
        self.logger = logging.getLogger(__name__)
        self.factory = TemporalClientFactory()

    async def Init_client(self):
        self.client = await self.factory.connect()

    async def _try_init_client(self) -> bool:
        try:
            await self.Init_client()
            return True
        except Exception:
            return False

    async def register_client(self):
        # Punto 6.6: se elimina el `event` de "worker confirmado activo" y el
        # polling de describe_task_queue. Temporal ya encola tareas aunque no
        # haya worker escuchando todavía; esta espera adicional no aportaba
        # ninguna garantía real y además podía quedar desactualizada si el
        # worker moría después de haberse confirmado una vez.
        worker_task = None

        while True:
            if self.client is None:
                if not await self._try_init_client():
                    await asyncio.sleep(5)
                    continue

            reconectar = False

            try:
                if worker_task is None or worker_task.done():
                    worker_task = asyncio.create_task(self.register_worker())

                await worker_task  # se queda aquí mientras el worker viva

            except RPCError as e:
                self.logger.error(e)
                reconectar = True

            except ValueError as e:
                self.logger.error("configuración inválida, no se puede continuar: %s", e)
                worker_task.cancel()
                await asyncio.gather(worker_task, return_exceptions=True)
                self.client = None
                raise

            except asyncio.CancelledError:
                self.logger.info("cliente temporal cancelado")
                if worker_task is not None:
                    worker_task.cancel()
                    await asyncio.gather(worker_task, return_exceptions=True)
                self.client = None
                raise

            except Exception:
                self.logger.exception("error inesperado")
                reconectar = True

            if reconectar:
                if worker_task is not None:
                    worker_task.cancel()
                    await asyncio.gather(worker_task, return_exceptions=True)
                self.client = None
                await asyncio.sleep(5)

    async def register_worker(self):
        try:
            n_worker = Worker(
                self.client,
                task_queue=TASK_QUEUE,
                workflows=[ReconWorkflow],
                activities=[sample_activity],
                max_concurrent_activities=WORKFLOW_CONCURRENCY,
            )
            await n_worker.run()

        except ValueError as e:
            self.logger.error(
                "Configuración inválida del worker (falta decorador @activity.defn o @workflow.defn?): %s", e
            )
            raise
        except RPCError as e:
            self.logger.error("Worker perdió conexión con el servidor de Temporal: %s", e)
            raise
        except Exception:
            self.logger.exception("error inesperado en worker.run, se reintentará")
            raise


CLASS_REGISTER = Class_Register()
