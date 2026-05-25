"""
Session Reviewer — Post-Trade Feedback Loop (Step 8)
====================================================
Runs after every trade closes. Compares predicted vs actual outcome.
Scores each specialist's accuracy and updates contest rankings.

From CryptoTrade (EMNLP 2024) + TradingGroup (arXiv 2508.17565):
  "Agents that review past trades outperform static rule systems."

Uses Gemini 3.1 Pro (native Google Search for real-time context).
Full implementation in Phase 2 — this is the interface + scoring logic.
"""

from loguru import logger

from app.config import settings
from app.services.llm_client import llm_client as llm_router
from app.agents.contest_filter import contest_filter


REVIEW_SYSTEM_PROMPT = (
    "You are a post-trade analyst at a quantitative crypto fund. "
    "Your job is to review a closed trade and score how well each "
    "specialist analyst predicted the outcome. "
    "Be objective and data-driven. "
    "Output ONLY valid JSON."
)

REVIEW_PROMPT = """Review this closed trade and score each specialist's prediction accuracy.

TRADE OUTCOME:
Symbol: {symbol}
Direction: {direction}
Entry: ${entry_price} -> Exit: ${exit_price}
P&L: ${pnl} ({pnl_pct}%)
Close Reason: {close_reason}
Duration: {duration}

META-AGENT REASONING AT ENTRY:
{meta_reasoning}

SPECIALIST REPORTS AT ENTRY:
Technical: {technical_report}
Sentiment: {sentiment_report}
On-Chain: {onchain_report}
Macro: {macro_report}

Score each specialist (0.0 = completely wrong, 1.0 = perfectly predicted):

Respond with JSON:
{{
  "technical_score": 0.0-1.0,
  "sentiment_score": 0.0-1.0,
  "onchain_score": 0.0-1.0,
  "macro_score": 0.0-1.0,
  "meta_accuracy": 0.0-1.0,
  "what_worked": "1-2 sentences about what signals were correct",
  "what_failed": "1-2 sentences about what signals were wrong",
  "lesson": "1 sentence actionable insight for future trades"
}}"""


class SessionReviewer:
    """
    Reviews closed trades and updates specialist contest rankings.
    """

    async def review_trade(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        exit_price: float,
        pnl: float,
        pnl_pct: float,
        close_reason: str,
        duration: str,
        meta_reasoning: str,
        specialist_reports: dict[str, dict],
    ) -> dict:
        """
        Review a closed trade and score specialist accuracy.
        Updates contest rankings automatically.
        """
        import orjson

        prompt = REVIEW_PROMPT.format(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            exit_price=exit_price,
            pnl=pnl,
            pnl_pct=pnl_pct,
            close_reason=close_reason,
            duration=duration,
            meta_reasoning=meta_reasoning[:500],
            technical_report=orjson.dumps(
                specialist_reports.get("technical", {}), option=orjson.OPT_INDENT_2
            ).decode(),
            sentiment_report=orjson.dumps(
                specialist_reports.get("sentiment", {}), option=orjson.OPT_INDENT_2
            ).decode(),
            onchain_report=orjson.dumps(
                specialist_reports.get("onchain", {}), option=orjson.OPT_INDENT_2
            ).decode(),
            macro_report=orjson.dumps(
                specialist_reports.get("macro", {}), option=orjson.OPT_INDENT_2
            ).decode(),
        )

        messages = [
            {"role": "system", "content": REVIEW_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        review = await llm_router.call(
            provider=settings.SESSION_REVIEWER_PROVIDER,
            model=settings.SESSION_REVIEWER_MODEL,
            messages=messages,
            temperature=0.1,
        )

        # Update contest rankings for each domain
        was_profitable = pnl > 0
        for domain in ["technical", "sentiment", "onchain", "macro"]:
            score_key = f"{domain}_score"
            quality = review.get(score_key, 0.5)
            # Update both variants — the session reviewer doesn't know which
            # variant was the winner, so we update the one that was used.
            # In full implementation, we track which variant was active.
            contest_filter.update_accuracy(
                domain=domain,
                variant="A",  # TODO: track active variant per trade
                was_correct=was_profitable,
                quality_score=quality,
            )

        logger.info(
            f"SESSION REVIEW [{symbol}]: "
            f"meta_accuracy={review.get('meta_accuracy', 0):.0%} | "
            f"tech={review.get('technical_score', 0):.0%} "
            f"sent={review.get('sentiment_score', 0):.0%} "
            f"chain={review.get('onchain_score', 0):.0%} "
            f"macro={review.get('macro_score', 0):.0%}"
        )
        logger.info(f"  lesson: {review.get('lesson', 'N/A')}")

        return review


# Singleton
session_reviewer = SessionReviewer()