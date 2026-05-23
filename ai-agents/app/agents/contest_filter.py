"""
Contest Filter — ContestTrade-Inspired Variant Ranking
======================================================
For each domain (technical, sentiment, onchain, macro), two specialist
variants compete. This filter picks the winner based on rolling accuracy.

From ContestTrade (arXiv 2508.00554):
  "Internal competition between agent variants eliminates noise
   from underperforming agents" — Sharpe 3.12, 52.8% CR

Scoring: accuracy_weight (60%) + reasoning_quality (40%)
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from loguru import logger

from app.config import settings


@dataclass
class VariantScore:
    domain: str
    variant: str                    # "A" or "B"
    correct_predictions: int = 0
    total_predictions: int = 0
    quality_scores: list[float] = field(default_factory=list)
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def accuracy(self) -> float:
        if self.total_predictions == 0:
            return 0.5  # Neutral prior
        return self.correct_predictions / self.total_predictions

    @property
    def avg_quality(self) -> float:
        if not self.quality_scores:
            return 0.5
        recent = self.quality_scores[-settings.CONTEST_HISTORY_WINDOW:]
        return sum(recent) / len(recent)

    @property
    def composite_score(self) -> float:
        return (
            settings.CONTEST_ACCURACY_WEIGHT * self.accuracy
            + settings.CONTEST_QUALITY_WEIGHT * self.avg_quality
        )


class ContestFilter:
    """
    Ranks competing specialist variants and picks winners.
    Maintains rolling accuracy per variant.
    """

    def __init__(self):
        self.scores: dict[str, VariantScore] = {}
        self._init_scores()

    def _init_scores(self):
        """Initialize scores for all 8 variants (4 domains x 2)."""
        for domain in ["technical", "sentiment", "onchain", "macro"]:
            for variant in ["A", "B"]:
                key = f"{domain}_{variant}"
                self.scores[key] = VariantScore(domain=domain, variant=variant)

    def filter_winners(
        self,
        specialist_reports: dict[str, dict],
    ) -> tuple[dict[str, dict], dict[str, dict]]:
        """
        Pick the winning variant per domain.

        Args:
            specialist_reports: {
                "technical_A": {...}, "technical_B": {...},
                "sentiment_A": {...}, ...
            }

        Returns:
            (winners, rankings)
            winners: {"technical": {...}, "sentiment": {...}, ...}
            rankings: {"technical": {"winner": "A", "A_score": 0.6, "B_score": 0.4}, ...}
        """
        winners = {}
        rankings = {}

        for domain in ["technical", "sentiment", "onchain", "macro"]:
            key_a = f"{domain}_A"
            key_b = f"{domain}_B"

            report_a = specialist_reports.get(key_a, {})
            report_b = specialist_reports.get(key_b, {})

            score_a = self.scores.get(key_a)
            score_b = self.scores.get(key_b)

            if not score_a or not score_b:
                # Fallback: pick A
                winners[domain] = report_a
                rankings[domain] = {"winner": "A", "reason": "no history"}
                continue

            composite_a = score_a.composite_score
            composite_b = score_b.composite_score

            if composite_a >= composite_b:
                winners[domain] = report_a
                winner_variant = "A"
            else:
                winners[domain] = report_b
                winner_variant = "B"

            rankings[domain] = {
                "winner": winner_variant,
                "A_score": round(composite_a, 3),
                "B_score": round(composite_b, 3),
                "A_accuracy": round(score_a.accuracy, 3),
                "B_accuracy": round(score_b.accuracy, 3),
            }

            logger.info(
                f"CONTEST [{domain}]: {winner_variant} wins "
                f"(A={composite_a:.3f} vs B={composite_b:.3f})"
            )

        return winners, rankings

    def update_accuracy(
        self,
        domain: str,
        variant: str,
        was_correct: bool,
        quality_score: float = 0.5,
    ):
        """
        Update a variant's accuracy after a trade closes.
        Called by session_reviewer after comparing prediction vs outcome.
        """
        key = f"{domain}_{variant}"
        score = self.scores.get(key)
        if not score:
            return

        score.total_predictions += 1
        if was_correct:
            score.correct_predictions += 1

        score.quality_scores.append(quality_score)
        # Keep only recent history
        if len(score.quality_scores) > settings.CONTEST_HISTORY_WINDOW * 2:
            score.quality_scores = score.quality_scores[-settings.CONTEST_HISTORY_WINDOW:]

        score.last_updated = datetime.now(timezone.utc)

        logger.info(
            f"CONTEST UPDATE [{key}]: "
            f"correct={was_correct}, "
            f"accuracy={score.accuracy:.1%} "
            f"({score.correct_predictions}/{score.total_predictions}), "
            f"composite={score.composite_score:.3f}"
        )

    def get_rankings(self) -> dict:
        """Full rankings for monitoring."""
        result = {}
        for domain in ["technical", "sentiment", "onchain", "macro"]:
            a = self.scores[f"{domain}_A"]
            b = self.scores[f"{domain}_B"]
            result[domain] = {
                "leader": "A" if a.composite_score >= b.composite_score else "B",
                "A": {
                    "accuracy": round(a.accuracy, 3),
                    "quality": round(a.avg_quality, 3),
                    "composite": round(a.composite_score, 3),
                    "trades": a.total_predictions,
                },
                "B": {
                    "accuracy": round(b.accuracy, 3),
                    "quality": round(b.avg_quality, 3),
                    "composite": round(b.composite_score, 3),
                    "trades": b.total_predictions,
                },
            }
        return result


# Singleton
contest_filter = ContestFilter()