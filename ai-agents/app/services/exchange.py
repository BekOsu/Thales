"""
Exchange Service — Paper & Live Order Execution
================================================
Wraps CCXT for order placement.
Paper mode simulates fills with slippage + fees.
Live mode places real orders on Binance.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from loguru import logger

from app.config import settings


@dataclass
class OrderResult:
    order_id: str
    symbol: str
    side: str                       # "buy" or "sell"
    quantity: float
    price: float                    # Fill price (with slippage in paper mode)
    fee: float                      # Fee paid
    mode: str                       # "paper" or "live"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    raw: dict = field(default_factory=dict)


class ExchangeService:
    """
    Handles order execution. Paper mode by default (EXCHANGE_SANDBOX=True).
    """

    PAPER_SLIPPAGE = 0.0005         # 0.05% slippage on market orders
    PAPER_TAKER_FEE = 0.001         # 0.1% taker fee

    def __init__(self):
        self._exchange = None
        self._paper_mode = settings.EXCHANGE_SANDBOX
        self._paper_orders: list[OrderResult] = []

    async def _get_exchange(self):
        """Lazy-init async CCXT exchange."""
        if self._exchange is None:
            import ccxt.async_support as ccxt
            exchange_class = getattr(ccxt, settings.EXCHANGE_ID)
            self._exchange = exchange_class({
                "apiKey": settings.EXCHANGE_API_KEY,
                "secret": settings.EXCHANGE_SECRET,
                "sandbox": settings.EXCHANGE_SANDBOX,
                "options": {"defaultType": "future"},
            })
        return self._exchange

    async def place_market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        current_price: float,
    ) -> OrderResult:
        """
        Place a market order.
        Paper mode: simulate with slippage + fees.
        Live mode: real CCXT order.
        """
        if self._paper_mode:
            return self._paper_fill(symbol, side, quantity, current_price)

        exchange = await self._get_exchange()
        order = await exchange.create_market_order(symbol, side, quantity)
        fill_price = float(order.get("average", order.get("price", current_price)))
        fee_cost = float(order.get("fee", {}).get("cost", 0))

        result = OrderResult(
            order_id=order["id"],
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=fill_price,
            fee=fee_cost,
            mode="live",
            raw=order,
        )
        logger.info(
            f"LIVE ORDER: {side.upper()} {quantity:.6f} {symbol} "
            f"@ ${fill_price:.2f} (fee: ${fee_cost:.4f})"
        )
        return result

    def _paper_fill(
        self,
        symbol: str,
        side: str,
        quantity: float,
        current_price: float,
    ) -> OrderResult:
        """Simulate a paper trade with slippage and fees."""
        # Apply slippage
        if side == "buy":
            fill_price = current_price * (1 + self.PAPER_SLIPPAGE)
        else:
            fill_price = current_price * (1 - self.PAPER_SLIPPAGE)

        fee = quantity * fill_price * self.PAPER_TAKER_FEE

        result = OrderResult(
            order_id=f"paper-{uuid.uuid4().hex[:12]}",
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=round(fill_price, 2),
            fee=round(fee, 4),
            mode="paper",
        )
        self._paper_orders.append(result)

        logger.info(
            f"PAPER ORDER: {side.upper()} {quantity:.6f} {symbol} "
            f"@ ${fill_price:.2f} (fee: ${fee:.4f}, "
            f"slippage: {self.PAPER_SLIPPAGE:.2%})"
        )
        return result

    async def get_current_price(self, symbol: str) -> float:
        """Fetch current mid-price."""
        exchange = await self._get_exchange()
        ticker = await exchange.fetch_ticker(symbol)
        bid = ticker.get("bid", 0)
        ask = ticker.get("ask", 0)
        if bid and ask:
            return (bid + ask) / 2
        return ticker.get("last", 0)

    async def get_prices(self, symbols: list[str]) -> dict[str, float]:
        """Fetch current prices for multiple symbols."""
        prices = {}
        exchange = await self._get_exchange()
        for symbol in symbols:
            try:
                ticker = await exchange.fetch_ticker(symbol)
                prices[symbol] = ticker.get("last", 0)
            except Exception as e:
                logger.warning(f"Failed to fetch price for {symbol}: {e}")
        return prices

    async def close(self):
        """Close exchange connection."""
        if self._exchange:
            await self._exchange.close()
            self._exchange = None

    def get_paper_orders(self) -> list[dict]:
        """Return paper order history for debugging."""
        return [
            {
                "order_id": o.order_id,
                "symbol": o.symbol,
                "side": o.side,
                "quantity": o.quantity,
                "price": o.price,
                "fee": o.fee,
                "timestamp": o.timestamp.isoformat(),
            }
            for o in self._paper_orders
        ]


# Singleton
exchange_service = ExchangeService()