import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException

from core.logging_config import configurar_logging

configurar_logging()  # único punto de configuración de logging, llamado una sola vez

from app.start import Class_Start  # noqa: E402 -- debe importarse DESPUÉS de
# configurar_logging(), ya que app.start y sus dependencias registran
# loggers de módulo al importarse; importar antes dejaría esos loggers sin
# el handler/formato configurado.

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    inicio = Class_Start()
    app.state.inicio = inicio  # accesible desde los endpoints vía request.app.state
    logger.info("corriendo programa")

    try:
        try:
            await inicio.start_up()
        except asyncio.CancelledError:
            logger.info("start_up cancelado")
            raise
        except Exception:
            logger.exception("error en start_up")
            raise

        yield
    finally:
        await inicio.shut_down()


app = FastAPI(
    lifespan=lifespan,
    # Punto 5.3: sin documentación pública de la API (no hay necesidad en
    # un servicio con un único endpoint /health).
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.get("/health")
async def health(request: Request):
    inicio: Class_Start = request.app.state.inicio
    if not inicio.healthy():
        raise HTTPException(status_code=503, detail="supervisor caído")
    return {"status": "ok"}
