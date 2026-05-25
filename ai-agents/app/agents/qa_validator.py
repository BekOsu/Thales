"""
QA Validator — Pre-Trade Quality Assurance
==========================================
From AgenticTrading (NeurIPS 2025): Goldman Sachs / Deutsche Bank pattern.
Checks meta-agent's decision BEFORE it hits the risk gate.

Catches:
  - Logical inconsistencies (stop-loss vs ATR)
  - Contradictions (reasoning says bearish but action=BUY)
  - Risk sanity (R:R < 2:1, position overlap)
  - Market context issues (low liquidity, major events)

Verdicts: PASS | REVISE (with critique, max 2 loops) | BLOCK
Uses Claude Sonnet 4.6 for strong contradiction detection.
"""

from loguru import logger

from app.config import settings
from app.services.llm_client import llm_client as llm_router


QA_SYSTEM_PROMPT = (
    "You are a senior risk QA analyst at a quantitative hedge fund. "
    "Your job is to VALIDATE trade decisions before execution. "
    "You are the last line of defense before real money is risked. "
    "Be strict. If something doesn't add up, flag it. "
    "Output ONLY valid JSON. No markdown."
)

QA_VALIDATION_PROMPT = """Review this trade decision for quality and consistency.

META-AGENT DECISION:
{meta_decision}

SPECIALIST REPORTS (winners only):
Technical: {technical_report}
Sentiment: {sentiment_report}
On-Chain: {onchain_report}
Macro: {macro_report}

CONTEST RANKINGS:
{contest_rankings}

CURRENT MARKET DATA:
ATR (14): {atr}
Current spread: {spread}
24h volume: {volume_24h}

PORTFOLIO STATE:
{portfolio_state}

CHECK EACH OF THESE:
1. LOGICAL CONSISTENCY: Does the stop-loss make sense given the ATR? Is the entry within current price range?
2. SPECIALIST ALIGNMENT: Does the confidence level match what the specialists are saying? If 3/4 are bearish but meta says BUY, why?
3. CONTRADICTION DETECTION: Does the reasoning contradict the action? (e.g., "macro is concerning" but confidence=0.9)
4. RISK SANITY: Is R:R >= 2:1? Is the position overlapping with existing positions?
5. MARKET CONTEXT: Is volume sufficient? Is spread too wide? Any major events in next 4 hours?

Respond with JSON:
{{
  "verdict": "PASS" | "REVISE" | "BLOCK",
  "issues": ["list of specific issues found"],
  "severity": "none" | "minor" | "major" | "critical",
  "critique": "specific feedback for meta-agent if REVISE (be precise about what to fix)",
  "reasoning": "1-2 sentences explaining your verdict"
}}"""


class QAValidator:
    """
    Pre-trade quality assurance gate.
    Uses Claude Sonnet 4.6 for strong contradiction detection.
    """

    async def validate(
        self,
        meta_decision: dict,
        specialist_reports: dict,
        contest_rankings: dict,
        market_data: dict,
        portfolio_state: dict,
    ) -> dict:
        """
        Validate a meta-agent trade decision.

        Returns:
            {"verdict": "PASS"|"REVISE"|"BLOCK", "issues": [...], ...}
        """
        # Build the validation prompt
        indicators = market_data.get("indicators", {})
        prompt = QA_VALIDATION_PROMPT.format(
            meta_decision=_safe_json(meta_decision),
            technical_report=_safe_json(specialist_reports.get("technical", {})),
            sentiment_report=_safe_json(specialist_reports.get("sentiment", {})),
            onchain_report=_safe_json(specialist_reports.get("onchain", {})),
            macro_report=_safe_json(specialist_reports.get("macro", {})),
            contest_rankings=_safe_json(contest_rankings),
            atr=indicators.get("atr", "N/A"),
            spread=market_data.get("spread", "N/A"),
            volume_24h=market_data.get("volume_24h", "N/A"),
            portfolio_state=_safe_json(portfolio_state),
        )

        messages = [
            {"role": "system", "content": QA_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        result = await llm_router.call(
            provider=settings.QA_VALIDATOR_PROVIDER,
            model=settings.QA_VALIDATOR_MODEL,
            messages=messages,
            temperature=0.05,  # Very low — we want consistent validation
        )

        verdict = result.get("verdict", "BLOCK")
        issues = result.get("issues", [])

        if verdict == "PASS":
            logger.info(f"QA PASS: no issues found")
        elif verdict == "REVISE":
            logger.warning(f"QA REVISE: {issues}")
        else:
            logger.error(f"QA BLOCK: {issues}")

        return result

    async def validate_with_revision(
        self,
        meta_decision: dict,
        specialist_reports: dict,
        contest_rankings: dict,
        market_data: dict,
        portfolio_state: dict,
        revision_count: int = 0,
    ) -> tuple[dict, bool]:
        """
        Validate and return whether another revision loop is needed.

        Returns:
            (qa_result, needs_revision)
            needs_revision is True only if verdict=REVISE and revision_count < max
        """
        result = await self.validate(
            meta_decision, specialist_reports, contest_rankings,
            market_data, portfolio_state,
        )

        verdict = result.get("verdict", "BLOCK")
        needs_revision = (
            verdict == "REVISE"
            and revision_count < settings.QA_MAX_REVISIONS
        )

        if needs_revision:
            logger.info(
                f"QA requesting revision {revision_count + 1}/{settings.QA_MAX_REVISIONS}"
            )

        return result, needs_revision


def _safe_json(obj: dict | list | str) -> str:
    """Convert to string safely for prompt insertion."""
    if isinstance(obj, str):
        return obj
    import orjson
    return orjson.dumps(obj, option=orjson.OPT_INDENT_2).decode()


# Singleton
qa_validator = QAValidator()