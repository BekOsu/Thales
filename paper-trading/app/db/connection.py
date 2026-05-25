"""Database connection and migration management."""

import asyncpg
from loguru import logger

from ..config import get_settings


class Database:
    """Database connection pool manager."""

    def __init__(self):
        self.pool = None
        self.settings = get_settings()

    async def connect(self):
        """Create connection pool."""
        try:
            self.pool = await asyncpg.create_pool(
                self.settings.database_url,
                min_size=2,
                max_size=10,
            )
            logger.info("Database connection pool created")
            await self.run_migrations()
        except Exception as e:
            logger.error(f"Failed to create connection pool: {e}")
            raise

    async def disconnect(self):
        """Close connection pool."""
        if self.pool:
            await self.pool.close()
            logger.info("Database connection pool closed")

    async def run_migrations(self):
        """Run database migrations on startup."""
        if not self.pool:
            logger.error("Connection pool not initialized")
            return

        async with self.pool.acquire() as conn:
            try:
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS trader_badges (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        user_id VARCHAR(100) NOT NULL,
                        badge VARCHAR(50) NOT NULL,
                        awarded_at TIMESTAMPTZ DEFAULT NOW(),
                        UNIQUE(user_id, badge)
                    );
                """)
                logger.info("Created trader_badges table")

                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS graduation_status (
                        user_id VARCHAR(100) PRIMARY KEY,
                        is_graduated BOOLEAN DEFAULT FALSE,
                        graduated_at TIMESTAMPTZ,
                        sharpe_ratio NUMERIC(8, 4),
                        sortino_ratio NUMERIC(8, 4),
                        max_drawdown NUMERIC(8, 4),
                        total_trades INTEGER,
                        win_rate NUMERIC(8, 4),
                        total_return NUMERIC(8, 4),
                        trading_days INTEGER,
                        last_evaluated_at TIMESTAMPTZ DEFAULT NOW()
                    );
                """)
                logger.info("Created graduation_status table")

            except Exception as e:
                logger.error(f"Migration failed: {e}")
                raise

    async def execute(self, query: str, *args):
        """Execute a query without returning results."""
        async with self.pool.acquire() as conn:
            return await conn.execute(query, *args)

    async def fetch(self, query: str, *args):
        """Fetch multiple rows."""
        async with self.pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def fetchval(self, query: str, *args):
        """Fetch single value."""
        async with self.pool.acquire() as conn:
            return await conn.fetchval(query, *args)

    async def fetchrow(self, query: str, *args):
        """Fetch single row."""
        async with self.pool.acquire() as conn:
            return await conn.fetchrow(query, *args)


db = Database()
