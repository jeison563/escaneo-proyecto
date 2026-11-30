import logging
import asyncio
from datetime import timedelta
from temporalio.service import RPCError
from temporalio.common import WorkflowIDConflictPolicy
from core.Sql_Data import DB
from core.config import (
    TASK_QUEUE,
    WORKFLOW_CONCURRENCY,
    LIMITE_GLOBAL_REINTENTOS,
    REDIS_STREAM_MAXLEN,
    RECLAIM_MIN_IDLE_MS,
    RECLAIM_INTERVALO_S,
)
from core.temporal_client_factory import TemporalClientFactory
from redis.exceptions import ResponseError
import redis.exceptions as redis_exceptions

STREAM = "cola:dominios"
GRUPO = "workers"


class Class_workflow:
    def __init__(self):
        self.client = None
        self.logger = logging.getLogger(__name__)
        self.factory = TemporalClientFactory()
        self._client_lock = asyncio.Lock()

    async def asegurar_grupo(self, redis, stream=STREAM, grupo=GRUPO):
        try:
            await redis.xgroup_create(name=stream, groupname=grupo, id="0", mkstream=True)
            self.logger.info("grupo de consumidores '%s' creado", grupo)
        except ResponseError as e:
            if "BUSYGROUP" in str(e):
                self.logger.info("grupo de consumidores '%s' ya existe", grupo)
            else:
                self.logger.error("error creando grupo de consumidores: %s", e)
                raise

    # Punto 2.3: cliente único, creado una vez. Ya NO se cierra ante cada
    # RPCError — el canal gRPC del SDK ya reconecta solo, y `close()` no
    # está disponible públicamente en el cliente (ver temporal_client_factory.py).
    async def _ensure_client(self):
        if self.client is not None:
            return
        async with self._client_lock:
            if self.client is None:
                self.client = await self.factory.connect()

    async def _reclaim_loop(self, redis_wrapper, stream=STREAM, grupo=GRUPO,
                             consumer="reclaimer", min_idle_ms=RECLAIM_MIN_IDLE_MS,
                             intervalo=RECLAIM_INTERVALO_S):
        """Reclama mensajes huérfanos: leídos de Redis pero cuyo proceso murió
        ANTES de lograr iniciar el workflow en Temporal (ventana de milisegundos
        ahora que el ACK ocurre al iniciar, no al terminar — ver 3.1). Ya no
        compite con workflows en curso de larga duración.
        """
        cursor = "0-0"

        while True:
            try:
                await asyncio.sleep(intervalo)

                cursor, mensajes_reclamados, _ = await redis_wrapper.get_client().xautoclaim(
                    name=stream,
                    groupname=grupo,
                    consumername=consumer,
                    min_idle_time=min_idle_ms,
                    start_id=cursor,
                    count=50,
                )

                if mensajes_reclamados:
                    self.logger.warning(
                        "reclamados %d mensajes huérfanos del stream %s", len(mensajes_reclamados), stream
                    )

                    for message_id, data in mensajes_reclamados:
                        dominio_data = data.get("dominio")
                        if not dominio_data:
                            await redis_wrapper.get_client().xack(stream, grupo, message_id)
                            continue

                        intentos_previos = int(data.get("intentos", 0) or 0)
                        nuevos_intentos = intentos_previos + 1

                        if nuevos_intentos >= LIMITE_GLOBAL_REINTENTOS:
                            self.logger.warning(
                                "dominio %r agotó reintentos tras quedar huérfano", dominio_data
                            )
                            try:
                                await DB.insert_dead_letter(
                                    f"reintentos agotados (huérfano) para {dominio_data}",
                                    nuevos_intentos, dominio_data,
                                )
                            except Exception:
                                self.logger.exception("no se pudo guardar dead letter para %r", dominio_data)
                            await redis_wrapper.get_client().xack(stream, grupo, message_id)
                        else:
                            # Punto 3.6: xadd + xack como UNA sola operación atómica,
                            # para que un crash entre ambas no deje mensajes duplicados.
                            async with redis_wrapper.get_client().pipeline(transaction=True) as pipe:
                                pipe.xadd(
                                    stream, {"dominio": dominio_data, "intentos": nuevos_intentos},
                                    maxlen=REDIS_STREAM_MAXLEN, approximate=True,
                                )
                                pipe.xack(stream, grupo, message_id)
                                await pipe.execute()

            except asyncio.CancelledError:
                self.logger.info("reclaim_loop cancelado")
                raise
            except redis_exceptions.RedisError:
                self.logger.warning("error de redis en reclaim_loop, se reintentará en el próximo ciclo")
            except Exception:
                self.logger.exception("error en reclaim_loop, reintentando en %ds", intervalo)

    async def workflow_disparador(self, redis_wrapper):
        # Punto 6.6: ya no se espera ningún `event` — se arranca directamente.
        await self.asegurar_grupo(redis_wrapper.get_client())

        reclaim_task = asyncio.create_task(self._reclaim_loop(redis_wrapper))

        try:
            async with asyncio.TaskGroup() as tg:
                for i in range(WORKFLOW_CONCURRENCY):
                    tg.create_task(self._worker_loop(redis_wrapper, consumer=f"worker-{i}"))
        finally:
            reclaim_task.cancel()
            await asyncio.gather(reclaim_task, return_exceptions=True)

    async def _worker_loop(self, redis_wrapper, consumer):
        while True:
            if self.client is None:
                try:
                    await self._ensure_client()
                except Exception:
                    self.logger.warning("no se pudo conectar a Temporal, reintentando en 5s")
                    await asyncio.sleep(5)
                    continue

            try:
                messages = await redis_wrapper.get_client().xreadgroup(
                    groupname=GRUPO,
                    consumername=consumer,
                    streams={STREAM: ">"},
                    count=10,
                    block=2000,
                )
            except redis_exceptions.RedisError as e:
                self.logger.error("error al leer de redis: %s", e)
                await asyncio.sleep(5)
                continue

            if not messages:
                continue

            stream_name, entries = messages[0]
            if not entries:
                continue

            # Punto 2.2: validar CADA mensaje antes de usarlo; un mensaje
            # malformado ya no puede tumbar todo el TaskGroup.
            tasks = []
            for message_id, data in entries:
                dominio = data.get("dominio")
                if not dominio:
                    self.logger.warning("mensaje sin campo 'dominio', descartado: %s", message_id)
                    try:
                        await redis_wrapper.get_client().xack(STREAM, GRUPO, message_id)
                    except redis_exceptions.RedisError:
                        self.logger.exception("no se pudo hacer ack de mensaje inválido")
                    continue
                try:
                    intentos_previos = int(data.get("intentos", 0) or 0)
                except (ValueError, TypeError):
                    intentos_previos = 0
                tasks.append(self._procesar_dominio(redis_wrapper, message_id, dominio, intentos_previos))

            if not tasks:
                continue

            result = await asyncio.gather(*tasks, return_exceptions=True)
            for e in result:
                if isinstance(e, Exception):
                    self.logger.error("error inesperado procesando un dominio del lote: %s", e)

    async def _procesar_dominio(self, redis_wrapper, message_id, dominio_data, intentos_previos):
        # Punto 3.1 (la corrección central): el ACK ocurre al INICIAR el
        # workflow, no al terminarlo. Un workflow puede tardar hasta 1 hora;
        # esperar su resultado antes de hacer ack hacía que _reclaim_loop
        # "robara" mensajes en curso, generando duplicados y dead letters
        # falsas. Ahora Redis solo es buffer de ingesta; la durabilidad y el
        # reintento del trabajo real los gestiona Temporal (ver
        # ReconWorkflow_.py, RetryPolicy).
        if self.client is None:
            try:
                await self._ensure_client()
            except Exception:
                self.logger.warning("no se pudo conectar a Temporal, se reintentará vía reclaim_loop")
                return  # sin ack: sigue en la PEL, reclaim_loop lo recuperará

        workflow_id = f"recon:{dominio_data}"

        try:
            await self.client.start_workflow(
                "ReconWorkflow.run",
                dominio_data,
                id=workflow_id,
                task_queue=TASK_QUEUE,
                execution_timeout=timedelta(hours=1),
                id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
            )
        except RPCError as e:
            self.logger.error("no se pudo comunicar con Temporal, se reintentará vía reclaim_loop: %s", e)
            return  # sin ack

        try:
            await redis_wrapper.get_client().xack(STREAM, GRUPO, message_id)
        except redis_exceptions.RedisError:
            # El workflow ya quedó registrado en Temporal de forma durable;
            # si el ack falla, en el peor caso se reclama y se reintenta
            # start_workflow, que es idempotente gracias a USE_EXISTING.
            self.logger.exception("no se pudo hacer ack tras iniciar workflow para %r", dominio_data)
            return

        self.logger.info("workflow iniciado para %r", dominio_data)
