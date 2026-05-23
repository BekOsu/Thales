"""
Contest Filter Tests — Verify Best Variant Wins
================================================
"""

import pytest
from unittest.mock import patch

from app.agents.contest_filter import ContestFilter


@pytest.fixture
def cf():
    with patch("app.agents.contest_filter.settings") as mock_settings:
        mock_settings.CONTEST_ACCURACY_WEIGHT = 0.6
        mock_settings.CONTEST_QUALITY_WEIGHT = 0.4
        mock_settings.CONTEST_HISTORY_WINDOW = 20
        yield ContestFilter()


@pytest.fixture
def mock_reports():
    """8 specialist reports (4 domains x 2 variants)."""
    return {
        "technical_A": {"score": 7, "bias": "BULLISH", "confidence": 0.8, "reasoning": "EMA cross"},
        "technical_B": {"score": 8, "bias": "BULLISH", "confidence": 0.9, "reasoning": "Breakout"},
        "sentiment_A": {"score": 6, "bias": "NEUTRAL", "confidence": 0.6, "reasoning": "Mixed"},
        "sentiment_B": {"score": 4, "bias": "BEARISH", "confidence": 0.7, "reasoning": "Fear"},
        "onchain_A": {"score": 7, "bias": "BULLISH", "confidence": 0.75, "reasoning": "Accumulation"},
        "onchain_B": {"score": 5, "bias": "NEUTRAL", "confidence": 0.5, "reasoning": "Normal"},
        "macro_A": {"score": 6, "bias": "NEUTRAL", "confidence": 0.65, "reasoning": "Stable"},
        "macro_B": {"score": 8, "bias": "BULLISH", "confidence": 0.85, "reasoning": "Rate cuts"},
    }


def test_filter_returns_4_winners(cf, mock_reports):
    """Should return exactly 4 winners (one per domain)."""
    winners, rankings = cf.filter_winners(mock_reports)
    assert len(winners) == 4
    assert "technical" in winners
    assert "sentiment" in winners
    assert "onchain" in winners
    assert "macro" in winners


def test_rankings_have_winner_field(cf, mock_reports):
    """Rankings should indicate which variant won."""
    _, rankings = cf.filter_winners(mock_reports)
    for domain, ranking in rankings.items():
        assert "winner" in ranking
        assert ranking["winner"] in ("A", "B")


def test_accuracy_updates(cf, mock_reports):
    """Updating accuracy should change composite scores."""
    # Give variant A a track record of wins
    for _ in range(5):
        cf.update_accuracy("technical", "A", was_correct=True, quality_score=0.9)
    # Give variant B a track record of losses
    for _ in range(5):
        cf.update_accuracy("technical", "B", was_correct=False, quality_score=0.3)

    winners, rankings = cf.filter_winners(mock_reports)
    # Variant A should now win technical due to better accuracy
    assert rankings["technical"]["winner"] == "A"


def test_no_crash_with_missing_variants(cf):
    """Filter should handle missing domain variants gracefully."""
    partial_reports = {
        "technical_A": {"score": 7, "bias": "BULLISH", "confidence": 0.8},
        "sentiment_A": {"score": 6, "bias": "NEUTRAL", "confidence": 0.6},
    }
    winners, rankings = cf.filter_winners(partial_reports)
    assert "technical" in winners


def test_get_rankings_empty(cf):
    """Rankings should work even with no history."""
    rankings = cf.get_rankings()
    assert isinstance(rankings, dict)