import asyncio
import logging
import time
from typing import Any, AsyncIterator
from weakref import WeakKeyDictionary

import asyncpg

from app.core.config import settings

logger = logging.getLogger("uvicorn")

# Module-level connection pool — initialised by init_db()
_pool: asyncpg.Pool | None = None
_IDLE_PROBE_SECONDS = 15.0
_last_verified_at: WeakKeyDictionary[Any, float] = WeakKeyDictionary()


async def init_db() -> None:
    """Create the asyncpg connection pool with automatic retry for transient network/DNS blips."""
    global _pool
    max_retries = 6
    for attempt in range(1, max_retries + 1):
        try:
            _pool = await asyncpg.create_pool(
                dsn=settings.DATABASE_URL,
                min_size=0,
                max_size=30,
                timeout=30,
                command_timeout=60,
                max_inactive_connection_lifetime=60.0,
                # Neon's -pooler endpoint uses PgBouncer transaction pooling.
                statement_cache_size=0,
            )
            # Verify connectivity with a quick query
            async with _pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
            logger.info("Successfully connected to Neon PostgreSQL pool.")
            return
        except Exception as err:
            if _pool is not None:
                await _pool.close()
                _pool = None
            if attempt == max_retries:
                logger.error("Failed to connect to Neon PostgreSQL after %d attempts: %s", max_retries, err)
                raise err
            logger.warning("Database connection attempt %d failed (%s). Retrying in 2 seconds...", attempt, err)
            await asyncio.sleep(2)


async def close_db() -> None:
    """Close the asyncpg connection pool. Called once at application shutdown."""
    global _pool
    _last_verified_at.clear()
    if _pool is not None:
        await _pool.close()
        _pool = None


async def get_conn() -> AsyncIterator[asyncpg.Connection]:
    """FastAPI dependency that yields a live connection from the pool."""
    if _pool is None:
        raise RuntimeError("Database pool has not been initialised. Call init_db() first.")

    connection: asyncpg.Connection | None = None
    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        candidate: asyncpg.Connection | None = None
        raw_con: Any = None
        try:
            candidate = await _pool.acquire()
            raw_con = getattr(candidate, "_con", candidate)
            last_ok = _last_verified_at.get(raw_con)
            now = time.monotonic()
            # Probe idle sockets so connections dropped by Neon auto-suspend
            # or PgBouncer timeouts are evicted and transparently replaced.
            if last_ok is None or (now - last_ok) >= _IDLE_PROBE_SECONDS:
                await candidate.execute("SELECT 1")
                _last_verified_at[raw_con] = time.monotonic()
            connection = candidate
            break
        except (
            asyncpg.PostgresConnectionError,
            asyncpg.InterfaceError,
            ConnectionError,
            OSError,
            TimeoutError,
        ) as err:
            logger.warning(
                "Stale or dropped database connection on attempt %d/%d (%s). Refreshing pool...",
                attempt,
                max_attempts,
                err,
            )
            if raw_con is not None:
                _last_verified_at.pop(raw_con, None)
            if candidate is not None:
                try:
                    candidate.terminate()
                except Exception:
                    pass
                try:
                    await _pool.release(candidate)
                except Exception:
                    pass
            await _pool.expire_connections()
            if attempt == max_attempts:
                raise
            await asyncio.sleep(0.25 * attempt)

    try:
        yield connection
    finally:
        if connection is not None:
            raw_con = getattr(connection, "_con", connection)
            try:
                await _pool.release(connection)
                _last_verified_at[raw_con] = time.monotonic()
            except Exception as err:
                _last_verified_at.pop(raw_con, None)
                logger.warning("Failed to release database connection cleanly: %s", err)
                try:
                    connection.terminate()
                except Exception:
                    pass
