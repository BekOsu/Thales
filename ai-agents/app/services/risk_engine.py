"""
Risk Engine — The Most Important Component
===========================================
From context.txt: "Loss prevention is more important than profit."

This is a HARD GATE. No trade passes without risk approval.
Every rule here exists because of real money lost to:
- Revenge trading after losses
- Oversized positions from greed
- No stop-loss discipline
- Trading without statistical edge
"""

from datetime import datetime, timezone, timedelta
from dataclasses import dataclass, field
from loguru import logger

from app.config import settings


@dataclass
class TradeProposal:
    symbol: str
    direction: str           # "LONG" or "SHORT"
    entry_price: float
    stop_loss: float
    take_profit: float
    confidence: float        # 0.0 to 1.0
    suggested_leverage: float = 1.0  # LLM suggests, risk engine caps
    reason: str = ""


@dataclass
class RiskDecision:
    approved: bool
    position_size_usd: float
    position_size_qty: float
    risk_usd: float          # Dollar amount at risk
    risk_reward_ratio: float
    rejection_reason: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class PortfolioState:
    capital: float = settings.STARTING_CAPITAL
    open_positions: list[dict] = field(default_factory=list)
    daily_pnl: float = 0.0
    total_pnl: float = 0.0
    peak_capital: float = settings.STARTING_CAPITAL
    trades_today: int = 0
    last_loss_time: datetime | None = None
    consecutive_losses: int = 0
    consecutive_wins: int = 0
    total_wins: int = 0
    total_trades: int = 0
    daily_reset_date: str = ""


class RiskEngine:
    """
    Hard-coded risk rules. NOT configurable by agents.
    Agents propose, risk engine disposes.
    """

    def __init__(self):
        self.portfolio = PortfolioState()
        self._reset_daily_if_needed()

    def _reset_daily_if_needed(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.portfolio.daily_reset_date != today:
            self.portfolio.daily_pnl = 0.0
            self.portfolio.trades_today = 0
            self.portfolio.daily_reset_date = today
            logger.info(f"Daily risk counters reset for {today}")

    def get_max_leverage(self) -> float:
        """
        Progressive leverage unlock based on proven track record.
        From research: start conservative, unlock as agent proves itself.
          < 20 wins: 1x (no leverage)
          20-49 wins with >55% win rate: 2x
          50+ wins with >55% win rate: 3x
        """
        win_rate = (self.portfolio.total_wins / self.portfolio.total_trades
                    if self.portfolio.total_trades > 0 else 0)

        if (self.portfolio.total_wins >= settings.TIER3_TRADE_THRESHOLD
                and win_rate >= settings.TIER_WIN_RATE_REQUIRED):
            return settings.MAX_LEVERAGE_TIER3
        elif (self.portfolio.total_wins >= settings.TIER2_TRADE_THRESHOLD
                and win_rate >= settings.TIER_WIN_RATE_REQUIRED):
            return settings.MAX_LEVERAGE_TIER2
        return settings.MAX_LEVERAGE_INITIAL

    def evaluate_trade(self, proposal: TradeProposal) -> RiskDecision:
        """
        Gate every trade through hard risk rules.
        Returns approved/rejected with position sizing.
        """
        self._reset_daily_if_needed()
        warnings = []

        # ── RULE 1: Daily loss limit ──────────────────────
        daily_loss_pct = abs(self.portfolio.daily_pnl) / self.portfolio.capital \
            if self.portfolio.daily_pnl < 0 else 0
        if daily_loss_pct >= settings.MAX_DAILY_LOSS:
            return RiskDecision(
                approved=False, position_size_usd=0, position_size_qty=0,
                risk_usd=0, risk_reward_ratio=0,
                rejection_reason=f"DAILY LOSS LIMIT: Lost {daily_loss_pct:.1%} today "
                                 f"(limit: {settings.MAX_DAILY_LOSS:.1%}). "
                                 f"Trading stopped until tomorrow.",
            )

        # ── RULE 2: Total drawdown limit ──────────────────
        drawdown = (self.portfolio.peak_capital - self.portfolio.capital) / \
                   self.portfolio.peak_capital
        if drawdown >= settings.MAX_TOTAL_DRAWDOWN:
            return RiskDecision(
                approved=False, position_size_usd=0, position_size_qty=0,
                risk_usd=0, risk_reward_ratio=0,
                rejection_reason=f"MAX DRAWDOWN: {drawdown:.1%} drawdown from peak "
                                 f"${self.portfolio.peak_capital:.2f}. "
                                 f"FULL STOP. Manual review required.",
            )

        # ── RULE 3: Max open positions ────────────────────
        if len(self.portfolio.open_positions) >= settings.MAX_OPEN_POSITIONS:
            return RiskDecision(
                approved=False, position_size_usd=0, position_size_qty=0,
                risk_usd=0, risk_reward_ratio=0,
                rejection_reason=f"MAX POSITIONS: {len(self.portfolio.open_positions)} "
                                 f"open (limit: {settings.MAX_OPEN_POSITIONS}). "
                                 f"Close one before opening new.",
            )

        # ── RULE 4: Minimum confidence ────────────────────
        if proposal.confidence < settings.MIN_CONFIDENCE:
            return RiskDecision(
                approved=False, position_size_usd=0, position_size_qty=0,
                risk_usd=0, risk_reward_ratio=0,
                rejection_reason=f"LOW CONFIDENCE: {proposal.confidence:.0%} "
                                 f"(minimum: {settings.MIN_CONFIDENCE:.0%}). "
                                 f"Not enough edge.",
            )

        # ── RULE 5: Cooldown after loss (anti-revenge) ────
        if self.portfolio.last_loss_time:
            cooldown_end = self.portfolio.last_loss_time + timedelta(
                minutes=settings.COOLDOWN_AFTER_LOSS_MINUTES
            )
            if datetime.now(timezone.utc) < cooldown_end:
                remaining = (cooldown_end - datetime.now(timezone.utc)).seconds // 60
                return RiskDecision(
                    approved=False, position_size_usd=0, position_size_qty=0,
                    risk_usd=0, risk_reward_ratio=0,
                    rejection_reason=f"COOLDOWN: {remaining}min remaining after last loss. "
                                     f"This prevents revenge trading.",
                )

        # ── RULE 6: Risk/Reward ratio ─────────────────────
        if proposal.direction == "LONG":
            risk_per_unit = proposal.entry_price - proposal.stop_loss
            reward_per_unit = proposal.take_profit - proposal.entry_price
        else:
            risk_per_unit = proposal.stop_loss - proposal.entry_price
            reward_per_unit = proposal.entry_price - proposal.take_profit

        if risk_per_unit <= 0:
            return RiskDecision(
                approved=False, position_size_usd=0, position_size_qty=0,
                risk_usd=0, risk_reward_ratio=0,
                rejection_reason="INVALID STOP: Stop loss must be below entry for LONG, "
                                 "above entry for SHORT.",
            )

        risk_reward = reward_per_unit / risk_per_unit
        if risk_reward < settings.MIN_RISK_REWARD:
            return RiskDecision(
                approved=False, position_size_usd=0, position_size_qty=0,
                risk_usd=0, risk_reward_ratio=risk_reward,
                rejection_reason=f"BAD R:R: {risk_reward:.1f}:1 "
                                 f"(minimum: {settings.MIN_RISK_REWARD:.1f}:1). "
                                 f"Need better entry or wider target.",
            )

        # ── RULE 7: Leverage cap (progressive unlock) ────
        max_leverage = self.get_max_leverage()
        effective_leverage = min(proposal.suggested_leverage, max_leverage)
        if proposal.suggested_leverage > max_leverage:
            warnings.append(
                f"Leverage capped: requested {proposal.suggested_leverage:.0f}x, "
                f"allowed {max_leverage:.0f}x "
                f"(wins: {self.portfolio.total_wins}, "
                f"rate: {self.portfolio.total_wins / max(self.portfolio.total_trades, 1):.0%})"
            )

        # ── POSITION SIZING (1% risk rule, leverage-adjusted) ─
        risk_usd = self.portfolio.capital * settings.MAX_RISK_PER_TRADE
        position_qty = risk_usd / risk_per_unit
        position_usd = position_qty * proposal.entry_price

        # Apply leverage to buying power (not to risk)
        max_position_usd = self.portfolio.capital * settings.MAX_POSITION_PCT * effective_leverage
        if position_usd > max_position_usd:
            position_usd = max_position_usd
            position_qty = position_usd / proposal.entry_price
            risk_usd = position_qty * risk_per_unit
            warnings.append(
                f"Position capped at {settings.MAX_POSITION_PCT:.0%} of capital "
                f"(${max_position_usd:.2f})"
            )

        # ── RULE 8: Cap position to leveraged capital ─────
        max_capital_usd = self.portfolio.capital * effective_leverage * 0.95
        if position_usd > max_capital_usd:
            position_usd = max_capital_usd
            position_qty = position_usd / proposal.entry_price
            risk_usd = position_qty * risk_per_unit
            warnings.append(
                f"Position reduced to {effective_leverage:.0f}x leveraged capital"
            )

        # ── WARNINGS ──────────────────────────────────────
        if self.portfolio.consecutive_losses >= 2:
            warnings.append(
                f"{self.portfolio.consecutive_losses} consecutive losses. "
                f"Consider reducing size or pausing."
            )
        if drawdown > 0.05:
            warnings.append(f"Drawdown at {drawdown:.1%} — approaching limit")

        logger.info(
            f"RISK APPROVED: {proposal.symbol} {proposal.direction} "
            f"${position_usd:.2f} (risk: ${risk_usd:.2f}, R:R {risk_reward:.1f}:1)"
        )

        return RiskDecision(
            approved=True,
            position_size_usd=round(position_usd, 2),
            position_size_qty=round(position_qty, 6),
            risk_usd=round(risk_usd, 2),
            risk_reward_ratio=round(risk_reward, 2),
            warnings=warnings,
        )

    def record_trade_result(self, pnl: float, symbol: str):
        """Update portfolio state after a trade closes."""
        self.portfolio.total_pnl += pnl
        self.portfolio.daily_pnl += pnl
        self.portfolio.capital += pnl
        self.portfolio.trades_today += 1
        self.portfolio.total_trades += 1

        if pnl < 0:
            self.portfolio.last_loss_time = datetime.now(timezone.utc)
            self.portfolio.consecutive_losses += 1
            self.portfolio.consecutive_wins = 0
            logger.warning(
                f"LOSS: {symbol} ${pnl:.2f} | "
                f"Daily P&L: ${self.portfolio.daily_pnl:.2f} | "
                f"Consecutive losses: {self.portfolio.consecutive_losses}"
            )
        else:
            self.portfolio.consecutive_losses = 0
            self.portfolio.consecutive_wins += 1
            self.portfolio.total_wins += 1
            logger.info(
                f"WIN: {symbol} +${pnl:.2f} | "
                f"Daily P&L: ${self.portfolio.daily_pnl:.2f} | "
                f"Total wins: {self.portfolio.total_wins}/{self.portfolio.total_trades} "
                f"({self.portfolio.total_wins / self.portfolio.total_trades:.0%}) | "
                f"Max leverage: {self.get_max_leverage():.0f}x"
            )

        # Update peak
        if self.portfolio.capital > self.portfolio.peak_capital:
            self.portfolio.peak_capital = self.portfolio.capital

    def get_status(self) -> dict:
        """Current risk status for monitoring."""
        self._reset_daily_if_needed()
        drawdown = (self.portfolio.peak_capital - self.portfolio.capital) / \
                   self.portfolio.peak_capital if self.portfolio.peak_capital > 0 else 0
        win_rate = (self.portfolio.total_wins / self.portfolio.total_trades
                    if self.portfolio.total_trades > 0 else 0)
        return {
            "capital": round(self.portfolio.capital, 2),
            "daily_pnl": round(self.portfolio.daily_pnl, 2),
            "total_pnl": round(self.portfolio.total_pnl, 2),
            "drawdown_pct": round(drawdown * 100, 2),
            "open_positions": len(self.portfolio.open_positions),
            "trades_today": self.portfolio.trades_today,
            "consecutive_losses": self.portfolio.consecutive_losses,
            "consecutive_wins": self.portfolio.consecutive_wins,
            "total_wins": self.portfolio.total_wins,
            "total_trades": self.portfolio.total_trades,
            "win_rate": round(win_rate * 100, 1),
            "max_leverage": self.get_max_leverage(),
            "can_trade": self._can_trade(),
        }

    def _can_trade(self) -> bool:
        """Quick check if trading is allowed right now."""
        self._reset_daily_if_needed()
        daily_loss = abs(self.portfolio.daily_pnl) / self.portfolio.capital \
            if self.portfolio.daily_pnl < 0 else 0
        drawdown = (self.portfolio.peak_capital - self.portfolio.capital) / \
                   self.portfolio.peak_capital
        if daily_loss >= settings.MAX_DAILY_LOSS:
            return False
        if drawdown >= settings.MAX_TOTAL_DRAWDOWN:
            return False
        if len(self.portfolio.open_positions) >= settings.MAX_OPEN_POSITIONS:
            return False
        if self.portfolio.last_loss_time:
            cooldown_end = self.portfolio.last_loss_time + timedelta(
                minutes=settings.COOLDOWN_AFTER_LOSS_MINUTES
            )
            if datetime.now(timezone.utc) < cooldown_end:
                return False
        return True


# Singleton
risk_engine = RiskEngine()