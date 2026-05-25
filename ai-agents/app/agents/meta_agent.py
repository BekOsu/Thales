"""
Meta-Agent — THE Brain of the Trading System
=============================================
Claude Opus 4.6 — #1 financial reasoning (87.82% on FinQA benchmark).

This agent receives 4 winning specialist reports (from contest filter),
reasons about conflicting signals, and outputs ONE trading decision.

Key principle: it does NOT average specialist scores.
It REASONS about WHY signals conflict and WHICH factor dominates RIGHT NOW.

From TradingAgents (arXiv 2412.20138, Sharpe 5.60):
  "Multi-agent debate framework where a meta-agent synthesizes
   competing specialist views through reasoning, not aggregation."
"""

import orjson
from loguru import logger

from app.config import settings
from app.services.llm_client import llm_client as llm_router
from app.services.risk_engine import TradeProposal


META_SYSTEM_PROMPT = (
    "You are the head trader at a disciplined crypto quantitative fund. "
    "You receive reports from 4 specialist analysts (technical, sentiment, on-chain, macro). "
    "Each report includes a score (1-10), bias, key factors, and reasoning. "
    "Your job: synthesize their views into ONE trading decision. "
    "DO NOT simply average scores. REASON about conflicts. "
    "If technical is bullish but macro is bearish, explain WHICH factor dominates RIGHT NOW and WHY. "
    "You have access to each specialist's track record (contest rankings). "
    "Weight more accurate specialists higher. "
    "Output ONLY valid JSON. No markdown, no explanation outside JSON."
)

META_DECISION_PROMPT = """Analyze these specialist reports and make ONE trading decision for {symbol}.

SPECIALIST REPORTS (contest winners — most accurate variant per domain):

TECHNICAL ({technical_accuracy}% accuracy):
{technical_report}

SENTIMENT ({sentiment_accuracy}% accuracy):
{sentiment_report}

ON-CHAIN ({onchain_accuracy}% accuracy):
{onchain_report}

MACRO ({macro_accuracy}% accuracy):
{macro_report}

PORTFOLIO STATE:
Capital: ${capital}
Open Positions: {open_positions}
Daily P&L: ${daily_pnl}
Drawdown: {drawdown}%
Max Leverage Allowed: {max_leverage}x

RECENT TRADE HISTORY:
{recent_trades}

AGENT MEMORY (similar past situations):
{memory_context}

{qa_critique}

RULES YOU MUST FOLLOW:
- Only BUY/SELL if confidence > 70%. Otherwise HOLD.
- Always specify exact stop_loss and take_profit levels.
- Risk/reward MUST be at least 2:1.
- If specialists conflict strongly (>3 point spread), default to HOLD unless one domain clearly dominates.
- Consider existing positions — don't double up on correlated exposure.
- Explain your reasoning: which specialist you weighted most and why.

Respond with JSON:
{{
  "action": "BUY" | "SELL" | "HOLD",
  "confidence": 0.0-1.0,
  "entry_price": float | null,
  "stop_loss": float | null,
  "take_profit": float | null,
  "suggested_leverage": 1-3,
  "regime": "TRENDING" | "SIDEWAYS" | "VOLATILE",
  "reasoning": "3-5 sentences: which specialists you weighted, how you resolved conflicts, why this action NOW",
  "what_would_change_my_mind": "1-2 sentences: conditions that would flip this decision"
}}"""


class MetaAgent:
    """
    The decision-making brain. Takes specialist reports + context,
    outputs a trade proposal or HOLD.
    """

    async def decide(
        self,
        symbol: str,
        specialist_reports: dict[str, dict],
        contest_rankings: dict[str, dict],
        portfolio_state: dict,
        recent_trades: list[dict],
        memory_context: str = "No similar past trades found.",
        qa_critique: str = "",
    ) -> dict:
        """
        Make a trading decision based on specialist reports.

        Returns the raw decision dict:
            {"action": "BUY"|"SELL"|"HOLD", "confidence": float, ...}
        """
        # Format QA critique if this is a revision loop
        critique_block = ""
        if qa_critique:
            critique_block = (
                "IMPORTANT — QA VALIDATOR FEEDBACK (address these issues):\n"
                f"{qa_critique}\n\n"
                "You MUST adjust your decision to address the above feedback. "
                "If the critique is valid, change your action or levels accordingly. "
                "If you disagree, explain specifically why in your reasoning."
            )

        # Build the prompt with all context
        prompt = META_DECISION_PROMPT.format(
            symbol=symbol,
            technical_accuracy=_get_accuracy(contest_rankings, "technical"),
            technical_report=_fmt(specialist_reports.get("technical", {})),
            sentiment_accuracy=_get_accuracy(contest_rankings, "sentiment"),
            sentiment_report=_fmt(specialist_reports.get("sentiment", {})),
            onchain_accuracy=_get_accuracy(contest_rankings, "onchain"),
            onchain_report=_fmt(specialist_reports.get("onchain", {})),
            macro_accuracy=_get_accuracy(contest_rankings, "macro"),
            macro_report=_fmt(specialist_reports.get("macro", {})),
            capital=portfolio_state.get("capital", settings.STARTING_CAPITAL),
            open_positions=_fmt(portfolio_state.get("open_details", [])),
            daily_pnl=portfolio_state.get("daily_pnl", 0),
            drawdown=portfolio_state.get("drawdown_pct", 0),
            max_leverage=portfolio_state.get("max_leverage", 1),
            recent_trades=_fmt(recent_trades) if recent_trades else "No trades yet.",
            memory_context=memory_context,
            qa_critique=critique_block,
        )

        messages = [
            {"role": "system", "content": META_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        # Call Claude Opus 4.6 — the strongest financial reasoning model
        decision = await llm_router.call(
            provider=settings.META_AGENT_PROVIDER,
            model=settings.META_AGENT_MODEL,
            messages=messages,
            temperature=0.15,  # Low for consistent financial decisions
        )

        action = decision.get("action", "HOLD")
        confidence = decision.get("confidence", 0)

        logger.info(
            f"META-AGENT [{symbol}]: {action} "
            f"confidence={confidence:.0%} "
            f"regime={decision.get('regime', 'UNKNOWN')} "
            f"{'(revision)' if qa_critique else ''}"
        )
        if action != "HOLD":
            logger.info(
                f"  entry=${decision.get('entry_price')}, "
                f"SL=${decision.get('stop_loss')}, "
                f"TP=${decision.get('take_profit')}, "
                f"leverage={decision.get('suggested_leverage', 1)}x"
            )
        logger.info(f"  reasoning: {decision.get('reasoning', '')[:200]}")

        return decision

    def decision_to_proposal(self, symbol: str, decision: dict) -> TradeProposal | None:
        """Convert a meta-agent decision dict to a TradeProposal for the risk engine."""
        if decision.get("action") == "HOLD":
            return None

        direction = "LONG" if decision["action"] == "BUY" else "SHORT"
        return TradeProposal(
            symbol=symbol,
            direction=direction,
            entry_price=decision["entry_price"],
            stop_loss=decision["stop_loss"],
            take_profit=decision["take_profit"],
            confidence=decision["confidence"],
            suggested_leverage=decision.get("suggested_leverage", 1.0),
            reason=decision.get("reasoning", ""),
        )


def _get_accuracy(rankings: dict, domain: str) -> str:
    """Extract winner's accuracy % from contest rankings."""
    info = rankings.get(domain, {})
    winner = info.get("winner", "A")
    acc = info.get(f"{winner}_accuracy", 0.5)
    return f"{acc * 100:.0f}"


def _fmt(obj) -> str:
    """Format dict/list as indented JSON string for prompt insertion."""
    if isinstance(obj, str):
        return obj
    return orjson.dumps(obj, option=orjson.OPT_INDENT_2).decode()


# Singleton
meta_agent = MetaAgent()