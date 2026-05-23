"""
LLM Router — Multi-Provider Routing with Cost Tracking
=======================================================
Routes requests to the strongest model per agent role.
Handles fallbacks, retries, rate limiting, and budget enforcement.

Provider assignments (from context.txt):
  Claude Opus 4.6:   Meta-agent + weekly reflection (best financial reasoning)
  Claude Sonnet 4.6: QA validator (contradiction detection)
  GPT-5.2:           8 specialist agents (best structured JSON)
  Gemini 3.1 Pro:    Session reviewer (native Google Search)
"""

import asyncio
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import orjson
from loguru import logger

from app.config import settings


@dataclass
class LLMCall:
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    success: bool = True
    error: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# Cost per 1M tokens (input/output) — 2026 pricing
PRICING = {
    "claude-opus-4-6":       {"input": 5.00, "output": 25.00},
    "claude-sonnet-4-6":     {"input": 3.00, "output": 15.00},
    "gpt-4.1-2025-04-14":    {"input": 2.00, "output": 8.00},
    "gemini-2.5-pro-preview-06-05": {"input": 2.50, "output": 15.00},
}

# Fallback chain: if primary fails, try next
FALLBACK_CHAIN = [
    ("openai", "gpt-4.1-2025-04-14"),
    ("anthropic", "claude-sonnet-4-6"),
    ("google", "gemini-2.5-pro-preview-06-05"),
]


class RateLimiter:
    """Simple sliding-window rate limiter."""

    def __init__(self, max_rpm: int):
        self.max_rpm = max_rpm
        self._timestamps: list[float] = []

    async def acquire(self):
        now = time.monotonic()
        # Remove timestamps older than 60s
        self._timestamps = [t for t in self._timestamps if now - t < 60]
        if len(self._timestamps) >= self.max_rpm:
            wait = 60 - (now - self._timestamps[0])
            logger.warning(f"Rate limit hit, waiting {wait:.1f}s")
            await asyncio.sleep(wait)
        self._timestamps.append(time.monotonic())


class LLMRouter:
    """
    Routes LLM calls to the correct provider/model per agent role.
    Tracks costs, enforces budget, handles retries and fallbacks.
    """

    def __init__(self):
        self._clients: dict[str, Any] = {}
        self._rate_limiter = RateLimiter(settings.LLM_MAX_RPM)
        self._daily_cost: float = 0.0
        self._daily_reset: str = ""
        self._call_log: list[LLMCall] = []
        self._total_tokens_this_cycle: int = 0

    def _get_client(self, provider: str):
        """Lazy-init LLM clients."""
        if provider in self._clients:
            return self._clients[provider]

        if provider == "anthropic":
            from langchain_anthropic import ChatAnthropic
            self._clients["anthropic_opus"] = ChatAnthropic(
                model=settings.META_AGENT_MODEL,
                api_key=settings.ANTHROPIC_API_KEY,
                timeout=settings.AGENT_TIMEOUT_SECONDS,
                max_tokens=4096,
            )
            self._clients["anthropic_sonnet"] = ChatAnthropic(
                model=settings.QA_VALIDATOR_MODEL,
                api_key=settings.ANTHROPIC_API_KEY,
                timeout=settings.AGENT_TIMEOUT_SECONDS,
                max_tokens=4096,
            )
            self._clients["anthropic"] = self._clients["anthropic_opus"]
        elif provider == "openai":
            from langchain_openai import ChatOpenAI
            self._clients["openai"] = ChatOpenAI(
                model=settings.SPECIALIST_MODEL,
                api_key=settings.OPENAI_API_KEY,
                timeout=settings.AGENT_TIMEOUT_SECONDS,
                max_tokens=4096,
            )
        elif provider == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI
            self._clients["google"] = ChatGoogleGenerativeAI(
                model=settings.SESSION_REVIEWER_MODEL,
                google_api_key=settings.GOOGLE_API_KEY,
                timeout=settings.AGENT_TIMEOUT_SECONDS,
                max_output_tokens=4096,
            )
        return self._clients.get(provider)

    def _reset_daily_if_needed(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self._daily_reset != today:
            self._daily_cost = 0.0
            self._daily_reset = today
            logger.info(f"LLM daily budget reset for {today}")

    def _estimate_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        pricing = PRICING.get(model, {"input": 5.0, "output": 25.0})
        return (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000

    def reset_cycle_tokens(self):
        """Reset per-cycle token counter. Call at start of each scan cycle."""
        self._total_tokens_this_cycle = 0

    async def call(
        self,
        provider: str,
        model: str,
        messages: list[dict],
        response_format: dict | None = None,
        temperature: float = 0.1,
    ) -> dict:
        """
        Make an LLM call with rate limiting, budget check, retries, and fallback.
        Returns parsed JSON dict.
        """
        self._reset_daily_if_needed()

        # Budget check
        if self._daily_cost >= settings.LLM_DAILY_BUDGET_USD:
            raise RuntimeError(
                f"Daily LLM budget exhausted: ${self._daily_cost:.2f} / "
                f"${settings.LLM_DAILY_BUDGET_USD:.2f}"
            )

        # Per-cycle token budget check
        if self._total_tokens_this_cycle >= settings.MAX_TOKENS_PER_CYCLE:
            raise RuntimeError(
                f"Cycle token budget exhausted: {self._total_tokens_this_cycle} / "
                f"{settings.MAX_TOKENS_PER_CYCLE}"
            )

        # Rate limit
        await self._rate_limiter.acquire()

        # Try primary, then fallback chain
        providers_to_try = [(provider, model)]
        for fb_provider, fb_model in FALLBACK_CHAIN:
            if fb_provider != provider:
                providers_to_try.append((fb_provider, fb_model))

        last_error = None
        for attempt_provider, attempt_model in providers_to_try:
            for retry in range(4):  # 1 initial + 3 retries
                try:
                    result = await self._invoke(
                        attempt_provider, attempt_model, messages,
                        response_format, temperature,
                    )
                    return result
                except Exception as e:
                    last_error = e
                    err_str = str(e).lower()
                    retryable = ("429" in err_str or "rate" in err_str or "500" in err_str or "502" in err_str or "503" in err_str or "529" in err_str) and "401" not in err_str and "404" not in err_str and "invalid" not in err_str
                    if retryable and retry < 3:
                        delay = (2 ** retry) + random.uniform(0, 0.5)
                        logger.warning(
                            f"LLM retryable error ({attempt_provider}/{attempt_model}), "
                            f"retry {retry + 1}/3 in {delay:.1f}s: {e}"
                        )
                        await asyncio.sleep(delay)
                    else:
                        logger.warning(
                            f"LLM call failed ({attempt_provider}/{attempt_model}): {e}"
                        )
                        break  # next provider

        raise RuntimeError(f"All LLM providers failed. Last error: {last_error}")

    async def _invoke(
        self,
        provider: str,
        model: str,
        messages: list[dict],
        response_format: dict | None,
        temperature: float,
    ) -> dict:
        """Invoke a specific provider/model and return parsed JSON."""
        client_key = provider
        if provider == "anthropic" and model == settings.QA_VALIDATOR_MODEL:
            client_key = "anthropic_sonnet"
        elif provider == "anthropic":
            client_key = "anthropic_opus"

        # Ensure client is initialized
        self._get_client(provider)
        client = self._clients.get(client_key)
        if not client:
            raise ValueError(f"No client for {client_key}")

        # Build langchain messages
        from langchain_core.messages import HumanMessage, SystemMessage
        lc_messages = []
        for msg in messages:
            if msg["role"] == "system":
                lc_messages.append(SystemMessage(content=msg["content"]))
            else:
                lc_messages.append(HumanMessage(content=msg["content"]))

        start = time.monotonic()

        # Some models (GPT-5) only support temperature=1
        invoke_kwargs = {}
        if provider != "openai":
            invoke_kwargs["temperature"] = temperature

        # Invoke with structured output if format provided
        if response_format and provider == "openai":
            response = await client.ainvoke(
                lc_messages,
                response_format=response_format,
                **invoke_kwargs,
            )
        else:
            response = await client.ainvoke(
                lc_messages,
                **invoke_kwargs,
            )

        latency_ms = int((time.monotonic() - start) * 1000)

        # Extract token usage
        usage = getattr(response, "usage_metadata", None) or {}
        input_tokens = getattr(usage, "input_tokens", 0) if hasattr(usage, "input_tokens") else usage.get("input_tokens", 0)
        output_tokens = getattr(usage, "output_tokens", 0) if hasattr(usage, "output_tokens") else usage.get("output_tokens", 0)

        cost = self._estimate_cost(model, input_tokens, output_tokens)
        self._daily_cost += cost
        self._total_tokens_this_cycle += input_tokens + output_tokens

        # Log call
        call_log = LLMCall(
            provider=provider, model=model,
            input_tokens=input_tokens, output_tokens=output_tokens,
            cost_usd=cost, latency_ms=latency_ms,
        )
        self._call_log.append(call_log)

        logger.info(
            f"LLM [{provider}/{model}] {input_tokens}+{output_tokens} tokens, "
            f"${cost:.4f}, {latency_ms}ms"
        )

        # Parse JSON from response
        content = response.content
        return self._parse_json(content)

    def _parse_json(self, content: str) -> dict:
        """Extract JSON from LLM response, handling markdown code blocks."""
        text = content.strip()
        # Strip markdown code fences
        if text.startswith("```"):
            lines = text.split("\n")
            # Remove first and last line (```json and ```)
            lines = [l for l in lines[1:] if not l.strip().startswith("```")]
            text = "\n".join(lines)
        return orjson.loads(text)

    def get_daily_cost(self) -> float:
        self._reset_daily_if_needed()
        return round(self._daily_cost, 4)

    def get_stats(self) -> dict:
        self._reset_daily_if_needed()
        return {
            "daily_cost_usd": round(self._daily_cost, 4),
            "daily_budget_usd": settings.LLM_DAILY_BUDGET_USD,
            "budget_remaining_usd": round(
                settings.LLM_DAILY_BUDGET_USD - self._daily_cost, 4
            ),
            "total_calls_today": len([
                c for c in self._call_log
                if c.timestamp.strftime("%Y-%m-%d") == self._daily_reset
            ]),
            "cycle_tokens": self._total_tokens_this_cycle,
            "cycle_token_budget": settings.MAX_TOKENS_PER_CYCLE,
        }


# Singleton
llm_router = LLMRouter()
