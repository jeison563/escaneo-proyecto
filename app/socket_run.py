import socket
import asyncio
import ipaddress
import hmac
from functools import partial
import logging
import redis.exceptions as redis_exceptions
from core.dominio_utils import dominio_seguro
from core.config import (
    SERVER_HOST,
    SERVER_PORT,
    SOCKET_TOTAL_TIMEOUT,
    MAX_MESSAGE_SIZE,
    DOMINIO_PROHIBIDO,
    DOMINIOS_AUTORIZADOS,
    TIMEOUT_CIERRE_CONEXIONES,
    SEMAFORO,
    SOCKET_AUTH_TOKEN,
)


class Class_Socket:
    def __init__(self):
        self.semaforo = None
        self.logger = logging.getLogger(__name__)
        self.dominios_prohibidos = {d.lower().strip() for d in DOMINIO_PROHIBIDO}
        self.dominios_autorizados = DOMINIOS_AUTORIZADOS  # punto 5.8: allowlist
        self.conexiones_activas: set[asyncio.Task] = set()
        self.server: asyncio.AbstractServer | None = None
        self._token_bytes = SOCKET_AUTH_TOKEN.encode()
        self.TOKEN_LEN = len(self._token_bytes)

    # ------------------------------------------------------------------
    # Arranque / apagado del servidor (punto 3.4: orden correcto de cierre)
    # ------------------------------------------------------------------
    async def socket_server_start(self, _redis_queue):
        self.semaforo = asyncio.Semaphore(SEMAFORO)

        self.server = await asyncio.start_server(
            partial(self.on_new_connection, _redis=_redis_queue),
            SERVER_HOST,
            SERVER_PORT,
        )

        try:
            async with self.server:
                await self.server.serve_forever()
        except PermissionError:
            self.logger.warning("Sin permisos para abrir el puerto")
            raise
        except socket.gaierror:
            self.logger.warning("Host inválido")
            raise
        except OSError:
            self.logger.exception("Error del sistema")
            raise
        except asyncio.CancelledError:
            self.logger.info("servidor cancelado: %s/%s", SERVER_HOST, SERVER_PORT)
            raise
        except Exception:
            self.logger.exception("Error inesperado")
            raise

    async def stop(self):
        if self.server is not None:
            self.server.close()                     # deja de aceptar nuevas conexiones
            await self.cerrar_conexiones_activas()   # cancela/espera las conexiones en curso
            await self.server.wait_closed()          # ahora retorna rápido
            self.server = None

    async def cerrar_conexiones_activas(self):
        if not self.conexiones_activas:
            return

        self.logger.info("esperando cierre de %d conexiones activas", len(self.conexiones_activas))
        pendientes = list(self.conexiones_activas)

        _, aun_pendientes = await asyncio.wait(pendientes, timeout=TIMEOUT_CIERRE_CONEXIONES)

        if aun_pendientes:
            self.logger.warning("cancelando %d conexiones que no cerraron a tiempo", len(aun_pendientes))
            for tarea in aun_pendientes:
                tarea.cancel()
            await asyncio.gather(*aun_pendientes, return_exceptions=True)

    # ------------------------------------------------------------------
    # Conexiones entrantes
    # NOTA (punto 1.7): el límite por-IP aquí es INEFECTIVO detrás de nginx
    # en modo stream (nginx ve siempre su propia IP de contenedor). El límite
    # real por IP del cliente se aplica en nginx (ver nginx.conf.template,
    # limit_conn_zone). Se deja este contador solo como límite global adicional
    # de defensa en profundidad, no como control por-IP real.
    # ------------------------------------------------------------------
    async def on_new_connection(self, reader, writer, _redis):
        if self.semaforo.locked():
            writer.close()
            await writer.wait_closed()
            return

        task = asyncio.current_task()
        self.conexiones_activas.add(task)

        try:
            async with self.semaforo:
                await self.handle_client(reader, writer, _redis)
        finally:
            self.conexiones_activas.discard(task)

    async def handle_client(self, reader, writer, _redis):
        peername = writer.get_extra_info("peername")
        self.logger.info("informacion del host: %s", peername)

        try:
            # Punto 5.7: deadline ÚNICO para TODA la interacción, no por-lectura.
            async with asyncio.timeout(SOCKET_TOTAL_TIMEOUT):
                token = await reader.readexactly(self.TOKEN_LEN)
                if not hmac.compare_digest(token, self._token_bytes):
                    self.logger.warning("token inválido desde %s", peername)
                    await self.enviar_respuesta(writer, "no autorizado")
                    return

                header = await reader.readexactly(8)

                # Punto 5.9: validación estricta del header (solo ASCII, solo dígitos)
                try:
                    header_str = header.decode("ascii", errors="strict").strip()
                    if not header_str.isascii() or not header_str.isdigit():
                        raise ValueError("formato no numérico")
                    longitud_header = int(header_str)
                except (ValueError, UnicodeDecodeError):
                    self.logger.warning("header inválido, no se pudo interpretar como longitud: %r", header)
                    await self.enviar_respuesta(writer, "header invalido")
                    return

                if longitud_header <= 0 or longitud_header > MAX_MESSAGE_SIZE:
                    self.logger.warning(
                        "longitud bytes del mensaje incorrecta: %d, longitud sugerida: %d",
                        longitud_header, MAX_MESSAGE_SIZE,
                    )
                    await self.enviar_respuesta(writer, "longitud incorrecta")
                    return

                data = await reader.readexactly(longitud_header)

                try:
                    dominio_data = data.decode().strip()
                except UnicodeDecodeError:
                    self.logger.warning("datos recibidos no son UTF-8 valido")
                    await self.enviar_respuesta(writer, "encoding invalido")
                    return

                if not self.verificar_dominio(dominio_data):
                    self.logger.warning("dominio prohibido o fuera de alcance: %r", dominio_data)
                    await self.enviar_respuesta(writer, "dominio prohibido")
                    return

                try:
                    await _redis.get_client().xadd(
                        "cola:dominios", {"dominio": dominio_data},
                        maxlen=100_000, approximate=True,
                    )
                except redis_exceptions.RedisError as e:
                    self.logger.warning("error de redis al encolar dominio: %s", e)
                    await self.enviar_respuesta(writer, "servicio no disponible, intenta mas tarde")
                    return

                await self.enviar_respuesta(writer, f"dominio recibido correctamente: {dominio_data}")

        except TimeoutError:
            self.logger.warning("tiempo total de interacción agotado para %s", peername)
        except asyncio.IncompleteReadError as e:
            self.logger.warning("conexión cerrada antes de recibir los datos esperados: %s", e)
        except ConnectionError as e:
            self.logger.warning("conexión terminada por el cliente: %s", e)
        except asyncio.CancelledError:
            self.logger.info("conexion cancelada")
            raise
        except Exception:
            self.logger.exception("error inesperado leyendo del socket")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                self.logger.exception("error al cerrar conexion")

    async def enviar_respuesta(self, writer, mensaje: str):
        try:
            writer.write(f"{mensaje}\n".encode())
            await writer.drain()
        except ConnectionError as e:
            self.logger.warning("no se pudo enviar respuesta al cliente: %s", e)

    # ------------------------------------------------------------------
    # Validación de dominio (punto 5.8: allowlist de dominios autorizados)
    # ------------------------------------------------------------------
    def verificar_dominio(self, data_dom: str) -> bool:
        try:
            dominio = dominio_seguro(data_dom)
        except ValueError:
            self.logger.warning("el formato del dominio es invalido: %r", data_dom)
            return False

        if self._es_ip(dominio):
            self.logger.warning("se envio ip en lugar de dominio: %r", dominio)
            return False

        if dominio in self.dominios_prohibidos:
            return False
        for prohibido in self.dominios_prohibidos:
            if dominio.endswith(f".{prohibido}"):
                return False

        # Allowlist: si está configurada, el dominio debe estar en ella (o ser
        # subdominio de uno autorizado). Si la allowlist está vacía, se permite
        # cualquier dominio que pase el resto de validaciones (comportamiento
        # por defecto para no romper despliegues sin configurar aún; se
        # recomienda SIEMPRE configurar DOMINIOS_AUTORIZADOS en producción).
        if self.dominios_autorizados:
            autorizado = dominio in self.dominios_autorizados or any(
                dominio.endswith(f".{d}") for d in self.dominios_autorizados
            )
            if not autorizado:
                self.logger.warning("dominio fuera del alcance autorizado: %r", dominio)
                return False

        return True

    @staticmethod
    def _es_ip(dominio: str) -> bool:
        try:
            ipaddress.ip_address(dominio)
            return True
        except ValueError:
            return False
