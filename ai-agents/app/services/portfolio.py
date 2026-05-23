"""
Portfolio Manager — Position & P&L Tracking
============================================
Tracks open/closed positions, calculates P&L, persists to PostgreSQL.
Works with risk_engine for state updates after trade close.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from loguru import logger

from app.config import settings


@dataclass
class Position:
    symbol: str
    direction: str                  # "LONG" or "SHORT"
    entry_price: float
    stop_loss: float
    take_profit: float
    quantity: float
    size_usd: float
    leverage: float = 1.0
    opened_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    order_id: str = ""
    unrealized_pnl: float = 0.0
    meta_reasoning: str = ""        # Why the agent opened this

    @property
    def risk_usd(self) -> float:
        if self.direction == "LONG":
            return self.quantity * (self.entry_price - self.stop_loss)
        return self.quantity * (self.stop_loss - self.entry_price)


@dataclass
class ClosedTrade:
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    stop_loss: float
    take_profit: float
    quantity: float
    size_usd: float
    leverage: float
    pnl: float
    pnl_pct: float
    opened_at: datetime
    closed_at: datetime
    close_reason: str               # "TP_HIT" | "SL_HIT" | "MANUAL" | "SIGNAL"
    meta_reasoning: str = ""
    specialist_reports: dict = field(default_factory=dict)
    qa_verdict: str = ""
    order_id: str = ""


class PortfolioManager:
    """
    Manages positions and trade history.
    In-memory with PostgreSQL persistence (async, added in Phase 2).
    """

    def __init__(self):
        self.capital: float = settings.STARTING_CAPITAL
        self.peak_capital: float = settings.STARTING_CAPITAL
        self.open_positions: list[Position] = []
        self.closed_trades: list[ClosedTrade] = []
        self.daily_pnl: float = 0.0
        self.total_pnl: float = 0.0
        self._daily_reset_date: str = ""

    def _reset_daily_if_needed(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self._daily_reset_date != today:
            self.daily_pnl = 0.0
            self._daily_reset_date = today

    def open_position(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        quantity: float,
        size_usd: float,
        leverage: float = 1.0,
        order_id: str = "",
        meta_reasoning: str = "",
    ) -> Position:
        """Record a new open position."""
        pos = Position(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            quantity=quantity,
            size_usd=size_usd,
            leverage=leverage,
            order_id=order_id,
            meta_reasoning=meta_reasoning,
        )
        self.open_positions.append(pos)
        logger.info(
            f"POSITION OPENED: {direction} {symbol} "
            f"qty={quantity:.6f} @ ${entry_price:.2f} "
            f"(SL: ${stop_loss:.2f}, TP: ${take_profit:.2f})"
        )
        return pos

    def close_position(
        self,
        symbol: str,
        exit_price: float,
        close_reason: str = "SIGNAL",
        specialist_reports: dict | None = None,
        qa_verdict: str = "",
    ) -> Optional[ClosedTrade]:
        """Close a position by symbol and record the trade."""
        self._reset_daily_if_needed()

        pos = next((p for p in self.open_positions if p.symbol == symbol), None)
        if not pos:
            logger.warning(f"No open position for {symbol}")
            return None

        # Calculate P&L
        if pos.direction == "LONG":
            pnl = pos.quantity * (exit_price - pos.entry_price)
        else:
            pnl = pos.quantity * (pos.entry_price - exit_price)

        pnl_pct = (pnl / pos.size_usd) * 100 if pos.size_usd > 0 else 0

        trade = ClosedTrade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            stop_loss=pos.stop_loss,
            take_profit=pos.take_profit,
            quantity=pos.quantity,
            size_usd=pos.size_usd,
            leverage=pos.leverage,
            pnl=round(pnl, 2),
            pnl_pct=round(pnl_pct, 2),
            opened_at=pos.opened_at,
            closed_at=datetime.now(timezone.utc),
            close_reason=close_reason,
            meta_reasoning=pos.meta_reasoning,
            specialist_reports=specialist_reports or {},
            qa_verdict=qa_verdict,
            order_id=pos.order_id,
        )
        self.closed_trades.append(trade)

        # Update capital
        self.capital += pnl
        self.total_pnl += pnl
        self.daily_pnl += pnl
        if self.capital > self.peak_capital:
            self.peak_capital = self.capital

        # Remove from open positions
        self.open_positions = [p for p in self.open_positions if p.symbol != symbol]

        log_fn = logger.info if pnl >= 0 else logger.warning
        log_fn(
            f"POSITION CLOSED: {pos.direction} {symbol} "
            f"PnL: ${pnl:.2f} ({pnl_pct:+.1f}%) "
            f"reason={close_reason}"
        )
        return trade

    def update_unrealized_pnl(self, prices: dict[str, float]):
        """Update unrealized P&L for all open positions using current prices."""
        for pos in self.open_positions:
            price = prices.get(pos.symbol)
            if price is None:
                continue
            if pos.direction == "LONG":
                pos.unrealized_pnl = pos.quantity * (price - pos.entry_price)
            else:
                pos.unrealized_pnl = pos.quantity * (pos.entry_price - price)

    def check_exits(self, prices: dict[str, float]) -> list[tuple[str, float, str]]:
        """
        Check if any open positions hit SL or TP.
        Returns list of (symbol, exit_price, reason) to close.
        """
        exits = []
        for pos in self.open_positions:
            price = prices.get(pos.symbol)
            if price is None:
                continue

            if pos.direction == "LONG":
                if price <= pos.stop_loss:
                    exits.append((pos.symbol, pos.stop_loss, "SL_HIT"))
                elif price >= pos.take_profit:
                    exits.append((pos.symbol, pos.take_profit, "TP_HIT"))
            else:  # SHORT
                if price >= pos.stop_loss:
                    exits.append((pos.symbol, pos.stop_loss, "SL_HIT"))
                elif price <= pos.take_profit:
                    exits.append((pos.symbol, pos.take_profit, "TP_HIT"))
        return exits

    def has_position(self, symbol: str) -> bool:
        return any(p.symbol == symbol for p in self.open_positions)

    def get_stats(self) -> dict:
        """Portfolio summary for monitoring and meta-agent context."""
        self._reset_daily_if_needed()
        drawdown = (
            (self.peak_capital - self.capital) / self.peak_capital
            if self.peak_capital > 0 else 0
        )
        wins = [t for t in self.closed_trades if t.pnl > 0]
        losses = [t for t in self.closed_trades if t.pnl <= 0]
        total = len(self.closed_trades)
        win_rate = len(wins) / total if total > 0 else 0

        return {
            "capital": round(self.capital, 2),
            "daily_pnl": round(self.daily_pnl, 2),
            "total_pnl": round(self.total_pnl, 2),
            "drawdown_pct": round(drawdown * 100, 2),
            "open_positions": len(self.open_positions),
            "open_details": [
                {
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "entry": p.entry_price,
                    "unrealized_pnl": round(p.unrealized_pnl, 2),
                }
                for p in self.open_positions
            ],
            "total_trades": total,
            "win_rate": round(win_rate * 100, 1),
            "avg_win": round(sum(t.pnl for t in wins) / len(wins), 2) if wins else 0,
            "avg_loss": round(sum(t.pnl for t in losses) / len(losses), 2) if losses else 0,
        }

    def get_recent_trades(self, n: int = 5) -> list[dict]:
        """Last N closed trades for meta-agent context."""
        return [
            {
                "symbol": t.symbol,
                "direction": t.direction,
                "pnl": t.pnl,
                "pnl_pct": t.pnl_pct,
                "close_reason": t.close_reason,
                "reasoning": t.meta_reasoning[:200],
            }
            for t in self.closed_trades[-n:]
        ]


# Singleton
portfolio = PortfolioManager()