"""
Human Gate Tests — Verify HITL Approval Logic
==============================================
"""

import pytest
from unittest.mock import patch

from app.agents.human_gate import HumanGate


@pytest.fixture
def gate():
    with patch("app.agents.human_gate.settings") as mock_settings:
        mock_settings.HITL_ENABLED = True
        mock_settings.HITL_AUTO_EXECUTE_ABOVE = 0.80
        mock_settings.HITL_REQUIRE_APPROVAL_ABOVE = 0.70
        mock_settings.HITL_LARGE_POSITION_PCT = 0.05
        mock_settings.HITL_FIRST_N_TRADES = 20
        mock_settings.HITL_APPROVAL_TIMEOUT_SECONDS = 300
        mock_settings.HITL_WEBHOOK_URL = None
        yield HumanGate()


def test_high_confidence_auto_approved(gate):
    """Trades above 80% confidence should auto-execute."""
    needs, reason = gate.should_require_approval(
        confidence=0.90,
        position_size_usd=40.0,
        capital=1000.0,
        total_trades=25,
    )
    assert needs is False


def test_medium_confidence_requires_approval(gate):
    """Trades between 70-80% confidence need human approval."""
    needs, reason = gate.should_require_approval(
        confidence=0.75,
        position_size_usd=40.0,
        capital=1000.0,
        total_trades=25,
    )
    assert needs is True
    assert "confidence" in reason.lower()


def test_large_position_requires_approval(gate):
    """Positions > 5% of capital need approval regardless of confidence."""
    needs, reason = gate.should_require_approval(
        confidence=0.95,
        position_size_usd=60.0,
        capital=1000.0,
        total_trades=25,
    )
    assert needs is True
    assert "large" in reason.lower() or "position" in reason.lower()


def test_first_n_trades_require_approval(gate):
    """First 20 trades always require approval."""
    needs, reason = gate.should_require_approval(
        confidence=0.95,
        position_size_usd=10.0,
        capital=1000.0,
        total_trades=5,
    )
    assert needs is True
    assert "first" in reason.lower() or "trust" in reason.lower()


def test_hitl_disabled_never_requires(gate):
    """When HITL is disabled, never require approval."""
    with patch("app.agents.human_gate.settings") as mock_settings:
        mock_settings.HITL_ENABLED = False
        gate2 = HumanGate()
        needs, _ = gate2.should_require_approval(
            confidence=0.50,
            position_size_usd=500.0,
            capital=1000.0,
            total_trades=0,
        )
        assert needs is False