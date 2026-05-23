"""Data loader for fetching historical OHLCV data from TimescaleDB."""

import pandas as pd
from datetime import datetime, timedelta
from typing import Optional, List
import psycopg2
from loguru import logger
from sqlalchemy import create_engine

from ..config import get_config


class DataLoader:
    """Load historical market data from TimescaleDB."""

    def __init__(self):
        """Initialize data loader with database connection."""
        self.config = get_config()
        self.engine = create_engine(self.config.database_url)
        logger.info(f"DataLoader initialized with database: {self.config.database_url.split('@')[-1]}")

    def load_ohlcv(
        self,
        symbol: str,
        exchange: str,
        timeframe: str = "1h",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> pd.DataFrame:
        """
        Load OHLCV data for a symbol.

        Args:
            symbol: Trading pair (e.g., "BTC/USDT")
            exchange: Exchange name (e.g., "binance")
            timeframe: Timeframe (e.g., "1m", "5m", "1h", "1d")
            start_date: Start date for data (default: config.history_days ago)
            end_date: End date for data (default: now)
            limit: Maximum number of rows to return

        Returns:
            DataFrame with columns: time, open, high, low, close, volume
        """
        # Default date range
        if end_date is None:
            end_date = datetime.now()
        if start_date is None:
            start_date = end_date - timedelta(days=self.config.data.history_days)

        # Build query
        query = f"""
            SELECT
                time_bucket('{self._timeframe_to_interval(timeframe)}', time) as time,
                FIRST(price, time) as open,
                MAX(price) as high,
                MIN(price) as low,
                LAST(price, time) as close,
                SUM(volume) as volume
            FROM market_data
            WHERE symbol = %(symbol)s
              AND exchange = %(exchange)s
              AND time >= %(start_date)s
              AND time <= %(end_date)s
            GROUP BY time_bucket('{self._timeframe_to_interval(timeframe)}', time)
            ORDER BY time ASC
        """

        # Add limit if specified
        if limit:
            query += f" LIMIT {limit}"

        try:
            # Execute query
            df = pd.read_sql(
                query,
                self.engine,
                params={
                    "symbol": symbol,
                    "exchange": exchange,
                    "start_date": start_date,
                    "end_date": end_date,
                },
            )

            # Validate data
            if df.empty:
                logger.warning(
                    f"No data found for {symbol} on {exchange} ({timeframe})"
                )
                return df

            # Set index
            df = df.set_index("time")

            # Ensure numeric types
            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")

            # Drop any rows with NaN
            df = df.dropna()

            logger.info(
                f"Loaded {len(df)} rows of {timeframe} data for {symbol} on {exchange}"
            )

            return df

        except Exception as e:
            logger.error(f"Error loading data: {e}")
            raise

    def load_multiple_symbols(
        self,
        symbols: List[str],
        exchange: str,
        timeframe: str = "1h",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> dict[str, pd.DataFrame]:
        """
        Load OHLCV data for multiple symbols.

        Args:
            symbols: List of trading pairs
            exchange: Exchange name
            timeframe: Timeframe
            start_date: Start date
            end_date: End date

        Returns:
            Dictionary mapping symbol to DataFrame
        """
        result = {}

        for symbol in symbols:
            try:
                df = self.load_ohlcv(
                    symbol=symbol,
                    exchange=exchange,
                    timeframe=timeframe,
                    start_date=start_date,
                    end_date=end_date,
                )
                result[symbol] = df
            except Exception as e:
                logger.error(f"Failed to load {symbol}: {e}")
                continue

        logger.info(f"Loaded data for {len(result)}/{len(symbols)} symbols")
        return result

    def load_latest(
        self,
        symbol: str,
        exchange: str,
        limit: int = 100,
    ) -> pd.DataFrame:
        """
        Load latest N data points.

        Args:
            symbol: Trading pair
            exchange: Exchange name
            limit: Number of latest rows to return

        Returns:
            DataFrame with latest data
        """
        query = """
            SELECT
                time,
                price as close,
                volume
            FROM market_data
            WHERE symbol = %(symbol)s
              AND exchange = %(exchange)s
            ORDER BY time DESC
            LIMIT %(limit)s
        """

        try:
            df = pd.read_sql(
                query,
                self.engine,
                params={
                    "symbol": symbol,
                    "exchange": exchange,
                    "limit": limit,
                },
            )

            # Reverse to chronological order
            df = df.iloc[::-1].reset_index(drop=True)

            # Set index
            df = df.set_index("time")

            # For simple price/volume data, create OHLC approximation
            df["open"] = df["close"]
            df["high"] = df["close"]
            df["low"] = df["close"]

            logger.info(f"Loaded {len(df)} latest rows for {symbol} on {exchange}")

            return df

        except Exception as e:
            logger.error(f"Error loading latest data: {e}")
            raise

    def get_available_symbols(self, exchange: Optional[str] = None) -> List[str]:
        """
        Get list of available symbols in the database.

        Args:
            exchange: Filter by exchange (optional)

        Returns:
            List of available symbols
        """
        query = "SELECT DISTINCT symbol FROM market_data"

        if exchange:
            query += f" WHERE exchange = '{exchange}'"

        try:
            df = pd.read_sql(query, self.engine)
            symbols = df["symbol"].tolist()

            logger.info(f"Found {len(symbols)} available symbols")
            return symbols

        except Exception as e:
            logger.error(f"Error fetching available symbols: {e}")
            return []

    def get_data_range(
        self, symbol: str, exchange: str
    ) -> tuple[Optional[datetime], Optional[datetime]]:
        """
        Get the date range of available data for a symbol.

        Args:
            symbol: Trading pair
            exchange: Exchange name

        Returns:
            Tuple of (start_date, end_date)
        """
        query = """
            SELECT
                MIN(time) as start_date,
                MAX(time) as end_date
            FROM market_data
            WHERE symbol = %(symbol)s
              AND exchange = %(exchange)s
        """

        try:
            df = pd.read_sql(
                query,
                self.engine,
                params={
                    "symbol": symbol,
                    "exchange": exchange,
                },
            )

            if df.empty:
                return None, None

            return df["start_date"].iloc[0], df["end_date"].iloc[0]

        except Exception as e:
            logger.error(f"Error fetching data range: {e}")
            return None, None

    def _timeframe_to_interval(self, timeframe: str) -> str:
        """
        Convert timeframe string to PostgreSQL interval.

        Args:
            timeframe: Timeframe (e.g., "1m", "5m", "1h", "1d")

        Returns:
            PostgreSQL interval string (e.g., "1 minute", "5 minutes", "1 hour")
        """
        timeframe_map = {
            "1m": "1 minute",
            "5m": "5 minutes",
            "15m": "15 minutes",
            "30m": "30 minutes",
            "1h": "1 hour",
            "2h": "2 hours",
            "4h": "4 hours",
            "6h": "6 hours",
            "12h": "12 hours",
            "1d": "1 day",
            "1w": "1 week",
        }

        return timeframe_map.get(timeframe, "1 hour")

    def check_connection(self) -> bool:
        """
        Check if database connection is working.

        Returns:
            True if connection is successful
        """
        try:
            # Try a simple query
            with self.engine.connect() as conn:
                result = conn.execute("SELECT 1")
                return result.fetchone()[0] == 1
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
            return False

    def close(self):
        """Close database connection."""
        if self.engine:
            self.engine.dispose()
            logger.info("Database connection closed")
