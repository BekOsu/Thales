"""
Human-in-the-Loop Gate — Selective Trade Approval
==================================================
Industry standard 2026: every production trading system uses HITL.
Pattern from TradingAgents (Fund Manager approves) + BlackRock Aladdin.

Uses LangGraph's interrupt_before for graph-level pausing:
  - High confidence (>80%): auto-execute, notify human after
  - Borderline (70-80%): pause, wait for human approval
  - Large positions (>5% capital): always require approval
  - First N trades: always require approval (trust-building)
  - Circuit breaker: full stop, manual reset

Notification via webhook (Slack/Telegram) + approval via API endpoint.
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

import httpx
from loguru import logger

from app.config import settings


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    AUTO_APPROVED = "auto_approved"


@dataclass
class ApprovalRequest:
    trade_id: str
    symbol: str
    action: str
    confidence: float
    entry_price: float
    stop_loss: float
    take_profit: float
    position_size_usd: float
    reasoning: str
    trigger_reason: str             # Why approval was requested
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    resolved_at: datetime | None = None
    human_note: str = ""


class HumanGate:
    """
    Selective human approval gate for trading decisions.
    Integrates with LangGraph via interrupt_before pattern.
    """

    def __init__(self):
        self._pending: dict[str, ApprovalRequest] = {}

    def should_require_approval(
        self,
        confidence: float,
        position_size_usd: float,
        capital: float,
        total_trades: int,
    ) -> tuple[bool, str]:
        """
        Decide if this trade needs human approval.

        Returns:
            (needs_approval, reason)
        """
        if not settings.HITL_ENABLED:
            return False, "hitl_disabled"

        position_pct = position_size_usd / capital if capital > 0 else 1.0

        # First N trades always need approval (trust-building phase)
        if total_trades < settings.HITL_FIRST_N_TRADES:
            return True, f"trust_building (trade {total_trades + 1}/{settings.HITL_FIRST_N_TRADES})"

        # Large positions always need approval
        if position_pct > settings.HITL_LARGE_POSITION_PCT:
            return True, f"large_position ({position_pct:.1%} of capital)"

        # Borderline confidence: 70-80%
        if confidence <= settings.HITL_AUTO_EXECUTE_ABOVE:
            return True, f"borderline_confidence ({confidence:.0%})"

        # High confidence: auto-execute
        return False, "high_confidence_auto"

    async def request_approval(
        self,
        symbol: str,
        action: str,
        confidence: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        position_size_usd: float,
        reasoning: str,
        trigger_reason: str,
    ) -> ApprovalRequest:
        """
        Create an approval request and notify the human.
        Returns the request (status=PENDING).
        """
        trade_id = f"trade-{uuid.uuid4().hex[:8]}"

        request = ApprovalRequest(
            trade_id=trade_id,
            symbol=symbol,
            action=action,
            confidence=confidence,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            position_size_usd=position_size_usd,
            reasoning=reasoning,
            trigger_reason=trigger_reason,
        )
        self._pending[trade_id] = request

        logger.info(
            f"HUMAN GATE: Approval requested for {action} {symbol} "
            f"(confidence={confidence:.0%}, reason={trigger_reason}) "
            f"trade_id={trade_id}"
        )

        # Send webhook notification
        await self._notify(request)

        return request

    async def wait_for_approval(
        self,
        trade_id: str,
    ) -> ApprovalRequest:
        """
        Wait for human approval with timeout.
        Returns the resolved request.
        """
        timeout = settings.HITL_APPROVAL_TIMEOUT_SECONDS
        elapsed = 0
        poll_interval = 2  # Check every 2 seconds

        while elapsed < timeout:
            request = self._pending.get(trade_id)
            if not request:
                break

            if request.status != ApprovalStatus.PENDING:
                return request

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        # Timeout — auto-reject for safety
        request = self._pending.get(trade_id)
        if request and request.status == ApprovalStatus.PENDING:
            request.status = ApprovalStatus.TIMEOUT
            request.resolved_at = datetime.now(timezone.utc)
            logger.warning(
                f"HUMAN GATE: Timeout after {timeout}s for {trade_id}. "
                f"Auto-rejected for safety."
            )

        return request

    def resolve(
        self,
        trade_id: str,
        approved: bool,
        note: str = "",
    ) -> ApprovalRequest | None:
        """
        Called by the API endpoint when human approves/rejects.
        POST /approve/{trade_id} {"approved": true/false, "note": "..."}
        """
        request = self._pending.get(trade_id)
        if not request:
            return None

        request.status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
        request.resolved_at = datetime.now(timezone.utc)
        request.human_note = note

        logger.info(
            f"HUMAN GATE: {request.status.value} by human — {trade_id} "
            f"{request.action} {request.symbol} "
            f"{'note: ' + note if note else ''}"
        )
        return request

    def get_pending(self) -> list[dict]:
        """Return all pending approval requests for the API."""
        return [
            {
                "trade_id": r.trade_id,
                "symbol": r.symbol,
                "action": r.action,
                "confidence": r.confidence,
                "entry_price": r.entry_price,
                "stop_loss": r.stop_loss,
                "take_profit": r.take_profit,
                "position_size_usd": r.position_size_usd,
                "reasoning": r.reasoning[:300],
                "trigger_reason": r.trigger_reason,
                "created_at": r.created_at.isoformat(),
                "seconds_remaining": max(
                    0,
                    settings.HITL_APPROVAL_TIMEOUT_SECONDS
                    - int((datetime.now(timezone.utc) - r.created_at).total_seconds()),
                ),
            }
            for r in self._pending.values()
            if r.status == ApprovalStatus.PENDING
        ]

    async def _notify(self, request: ApprovalRequest):
        """Send webhook notification to Slack/Telegram."""
        if not settings.HITL_WEBHOOK_URL:
            return

        payload = {
            "text": (
                f"*Trade Approval Required* ({request.trigger_reason})\n"
                f"*{request.action}* {request.symbol} @ ${request.entry_price:.2f}\n"
                f"Confidence: {request.confidence:.0%} | "
                f"Size: ${request.position_size_usd:.2f}\n"
                f"SL: ${request.stop_loss:.2f} | TP: ${request.take_profit:.2f}\n"
                f"Reasoning: {request.reasoning[:200]}\n"
                f"ID: `{request.trade_id}` — "
                f"Approve: POST /approve/{request.trade_id}"
            ),
        }

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                await client.post(settings.HITL_WEBHOOK_URL, json=payload)
        except Exception as e:
            logger.warning(f"HITL webhook notification failed: {e}")


# Singleton
human_gate = HumanGate()