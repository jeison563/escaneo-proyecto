import logging
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from core.config import DB_URL, SQL_ECHO, MAX_WORKERS, MAX_OVERFLOWS

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class Salida_final(Base):
    __tablename__ = "salida_final_dominio"

    id: Mapped[int] = mapped_column(primary_key=True)
    result: Mapped[dict] = mapped_column(JSONB)
    domain: Mapped[str] = mapped_column(String, unique=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class Nuclei(Base):
    __tablename__ = "nuclei"

    id: Mapped[int] = mapped_column(primary_key=True)
    result: Mapped[dict] = mapped_column(JSONB)
    domain: Mapped[str] = mapped_column(String, unique=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class DeadLetter(Base):
    __tablename__ = "dead_letter"

    id: Mapped[int] = mapped_column(primary_key=True)
    error: Mapped[str] = mapped_column(String)
    intentos: Mapped[int] = mapped_column(Integer, default=0)
    domain: Mapped[str] = mapped_column(String, index=True)
    date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class Base_Sql:
    def __init__(self):
        logger.info("Inicializando conexión a base de datos...")
        self.engine = create_async_engine(
            DB_URL,
            echo=SQL_ECHO,
            pool_size=MAX_WORKERS,
            max_overflow=MAX_OVERFLOWS,
            pool_pre_ping=True,
        )
        self._session_factory = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )
        logger.info("Conexión a base de datos inicializada")

    def get_session(self) -> AsyncSession:
        return self._session_factory()

    async def create_tables(self):
        try:
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                logger.info("Tablas creadas exitosamente")
        except OperationalError as e:
            logger.warning("no se pudo conectar a la base de datos %s", e)
            raise
        except ProgrammingError as e:
            logger.warning("error de permisos o esquema al crear tablas: %s", e)
            raise
        except Exception:
            logger.exception("Error inesperado creando tablas")
            raise

    async def close(self):
        await self.engine.dispose()

    async def insert_dead_letter(self, error: str, intentos: int, domain: str):
        try:
            async with self._session_factory() as session:
                async with session.begin():
                    session.add(DeadLetter(error=error, intentos=intentos, domain=domain))
                logger.info("Dead letter insertada para %r", domain)
        except Exception:
            logger.exception("Error insertando dead letter para %r", domain)
            raise

    async def Upsert(self, model, Result, Domain):
        try:
            async with self._session_factory() as session:
                async with session.begin():
                    stmt = pg_insert(model).values(result=Result, domain=Domain)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["domain"],
                        set_={"result": stmt.excluded.result},
                    )
                    await session.execute(stmt)
                logger.info("Datos upserted para dominio: %r", Domain)
        except IntegrityError:
            logger.exception("Error de integridad al insertar %r", Domain)
            raise
        except OperationalError:
            logger.exception("Error operacional en BD para %r", Domain)
            raise
        except Exception:
            logger.exception("Error inesperado en Upsert para %r", Domain)
            raise

    async def UpsertMany(self, model, items: list[dict]):
        """items: [{'domain': ..., 'result': ...}, ...]
        Un solo INSERT ... ON CONFLICT DO UPDATE para todo el lote (punto 4.2).
        """
        if not items:
            return
        try:
            async with self._session_factory() as session:
                async with session.begin():
                    stmt = pg_insert(model).values(items)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["domain"],
                        set_={"result": stmt.excluded.result},
                    )
                    await session.execute(stmt)
                logger.info("UpsertMany: %d registros actualizados", len(items))
        except Exception:
            logger.exception("Error inesperado en UpsertMany")
            raise


DB = Base_Sql()
