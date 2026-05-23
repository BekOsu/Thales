"""
Risk Engine Tests — Verify Every Rule Rejects Bad Trades
=========================================================
The risk engine is the most critical component. Every rule
must be tested to ensure it correctly blocks unsafe trades.
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

from app.services.risk_engine import RiskEngine, TradeProposal


@pytest.fixture
def engine():
    """Fresh risk engine with default settings for each test."""
    with patch("app.services.risk_engine.settings") as mock_settings:
        mock_settings.STARTING_CAPITAL = 1000.0
        mock_settings.MAX_RISK_PER_TRADE = 0.01
        mock_settings.MAX_DAILY_LOSS = 0.03
        mock_settings.MAX_TOTAL_DRAWDOWN = 0.10
        mock_settings.MAX_OPEN_POSITIONS = 3
        mock_settings.MIN_RISK_REWARD = 2.0
        mock_settings.MIN_CONFIDENCE = 0.70
        mock_settings.MAX_POSITION_PCT = 0.10
        mock_settings.COOLDOWN_AFTER_LOSS_MINUTES = 60
        mock_settings.MAX_LEVERAGE_INITIAL = 1.0
        mock_settings.MAX_LEVERAGE_TIER2 = 2.0
        mock_settings.MAX_LEVERAGE_TIER3 = 3.0
        mock_settings.TIER2_TRADE_THRESHOLD = 20
        mock_settings.TIER3_TRADE_THRESHOLD = 50
        mock_settings.TIER_WIN_RATE_REQUIRED = 0.55
        e = RiskEngine()
        # Override defaults since PortfolioState defaults are evaluated at import time
        e.portfolio.capital = 1000.0
        e.portfolio.peak_capital = 1000.0
        yield e


@pytest.fixture
def good_proposal():
    """A valid BTC trade proposal that should pass all rules."""
    return TradeProposal(
        symbol="BTC/USDT",
        direction="LONG",
        entry_price=50000.0,
        stop_loss=49500.0,     # $500 risk per unit
        take_profit=51500.0,   # $1500 reward -> 3:1 R:R
        confidence=0.85,
        suggested_leverage=1.0,
    )


def test_good_trade_approved(engine, good_proposal):
    """A valid trade should be approved."""
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is True
    assert result.position_size_usd > 0
    assert result.risk_reward_ratio >= 2.0


def test_daily_loss_limit_rejects(engine, good_proposal):
    """Trading should stop after 3% daily loss."""
    engine.portfolio.daily_pnl = -35.0  # 3.5% of $1000
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is False
    assert "DAILY LOSS LIMIT" in result.rejection_reason


def test_total_drawdown_rejects(engine, good_proposal):
    """Full stop after 10% total drawdown."""
    engine.portfolio.capital = 890.0  # 11% drawdown from peak 1000
    engine.portfolio.peak_capital = 1000.0
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is False
    assert "MAX DRAWDOWN" in result.rejection_reason


def test_max_positions_rejects(engine, good_proposal):
    """No more than 3 open positions."""
    engine.portfolio.open_positions = [{"s": "A"}, {"s": "B"}, {"s": "C"}]
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is False
    assert "MAX POSITIONS" in result.rejection_reason


def test_low_confidence_rejects(engine, good_proposal):
    """Reject trades below 70% confidence."""
    good_proposal.confidence = 0.60
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is False
    assert "LOW CONFIDENCE" in result.rejection_reason


def test_cooldown_after_loss(engine, good_proposal):
    """60-minute cooldown after a loss prevents revenge trading."""
    engine.portfolio.last_loss_time = datetime.now(timezone.utc) - timedelta(minutes=30)
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is False
    assert "COOLDOWN" in result.rejection_reason


def test_cooldown_expired_allows(engine, good_proposal):
    """Trade allowed after cooldown expires."""
    engine.portfolio.last_loss_time = datetime.now(timezone.utc) - timedelta(minutes=90)
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is True


def test_bad_risk_reward_rejects(engine):
    """Reject trades with R:R below 2:1."""
    bad_rr = TradeProposal(
        symbol="BTC/USDT",
        direction="LONG",
        entry_price=50000.0,
        stop_loss=49000.0,     # $1000 risk
        take_profit=50500.0,   # $500 reward -> 0.5:1 R:R
        confidence=0.85,
    )
    result = engine.evaluate_trade(bad_rr)
    assert result.approved is False
    assert "BAD R:R" in result.rejection_reason


def test_invalid_stop_loss_rejects(engine):
    """Reject LONG with stop above entry."""
    bad_sl = TradeProposal(
        symbol="BTC/USDT",
        direction="LONG",
        entry_price=50000.0,
        stop_loss=51000.0,     # Stop ABOVE entry for LONG
        take_profit=55000.0,
        confidence=0.85,
    )
    result = engine.evaluate_trade(bad_sl)
    assert result.approved is False
    assert "INVALID STOP" in result.rejection_reason


def test_short_trade_valid(engine):
    """SHORT trades should work with inverted SL/TP."""
    short = TradeProposal(
        symbol="ETH/USDT",
        direction="SHORT",
        entry_price=3000.0,
        stop_loss=3100.0,      # $100 risk
        take_profit=2700.0,    # $300 reward -> 3:1 R:R
        confidence=0.80,
    )
    result = engine.evaluate_trade(short)
    assert result.approved is True
    assert result.risk_reward_ratio >= 2.0


def test_leverage_capped_at_tier(engine, good_proposal):
    """Requested leverage should be capped to unlocked tier."""
    good_proposal.suggested_leverage = 5.0
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is True
    assert len(result.warnings) > 0
    assert any("Leverage capped" in w for w in result.warnings)


def test_progressive_leverage_tier2(engine, good_proposal):
    """Tier 2 (2x) unlocks after 20 wins at 55%+ win rate."""
    engine.portfolio.total_wins = 22
    engine.portfolio.total_trades = 35  # 63% WR
    assert engine.get_max_leverage() == 2.0


def test_progressive_leverage_tier3(engine, good_proposal):
    """Tier 3 (3x) unlocks after 50 wins at 55%+ win rate."""
    engine.portfolio.total_wins = 55
    engine.portfolio.total_trades = 90  # 61% WR
    assert engine.get_max_leverage() == 3.0


def test_leverage_locked_below_win_rate(engine):
    """Leverage stays at 1x if win rate is below 55%."""
    engine.portfolio.total_wins = 25
    engine.portfolio.total_trades = 60  # 42% WR — below threshold
    assert engine.get_max_leverage() == 1.0


def test_record_win_updates_state(engine):
    """Recording a win should update all counters."""
    engine.record_trade_result(50.0, "BTC/USDT")
    assert engine.portfolio.total_wins == 1
    assert engine.portfolio.total_trades == 1
    assert engine.portfolio.consecutive_wins == 1
    assert engine.portfolio.consecutive_losses == 0
    assert engine.portfolio.capital == 1050.0


def test_record_loss_updates_state(engine):
    """Recording a loss should update all counters + set cooldown."""
    engine.record_trade_result(-20.0, "BTC/USDT")
    assert engine.portfolio.total_wins == 0
    assert engine.portfolio.total_trades == 1
    assert engine.portfolio.consecutive_losses == 1
    assert engine.portfolio.last_loss_time is not None
    assert engine.portfolio.capital == 980.0


def test_consecutive_loss_warning(engine, good_proposal):
    """2+ consecutive losses should produce a warning."""
    engine.portfolio.consecutive_losses = 3
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is True
    assert any("consecutive losses" in w for w in result.warnings)


def test_position_size_respects_1pct_rule(engine, good_proposal):
    """Position sizing should risk at most 1% of capital."""
    result = engine.evaluate_trade(good_proposal)
    assert result.approved is True
    # 1% of $1000 = $10 max risk
    assert result.risk_usd <= 10.01  # small float tolerance