"""
LLM Client — HTTP Interface to LiteLLM Proxy
=============================================
Calls LiteLLM's OpenAI-compatible /v1/chat/completions endpoint.
Maintains local cost tracking and cycle token budgeting.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx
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


PRICING = {
    "claude-opus-4-6": {"input": 5.00, "output": 25.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "gpt-4.1-2025-04-14": {"input": 2.00, "output": 8.00},
    "gemini-2.5-pro-preview-06-05": {"input": 2.50, "output": 15.00},
}


class LLMClient:
    """
    HTTP client for LiteLLM Proxy (OpenAI-compatible API).
    Maintains local cost tracking and cycle token budgets.
    provider param is accepted for interface compatibility but LiteLLM routes by model name.
    """

    def __init__(self):
        self._client: httpx.AsyncClient | None = None
        self._daily_cost: float = 0.0
        self._daily_reset: str = ""
        self._call_log: list[LLMCall] = []
        self._total_tokens_this_cycle: int = 0

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=settings.AGENT_TIMEOUT_SECONDS)
        return self._client

    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None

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
        Call LiteLLM Proxy at /v1/chat/completions.
        provider is ignored — LiteLLM routes based on model name via litellm.yaml.
        Returns parsed JSON dict from the model's text response.
        """
        self._reset_daily_if_needed()

        if not settings.LLM_ROUTER_URL:
            raise RuntimeError("LLM_ROUTER_URL not configured. LiteLLM Proxy is required.")

        if self._daily_cost >= settings.LLM_DAILY_BUDGET_USD:
            raise RuntimeError(
                f"Daily LLM budget exhausted: ${self._daily_cost:.2f} / "
                f"${settings.LLM_DAILY_BUDGET_USD:.2f}"
            )

        if self._total_tokens_this_cycle >= settings.MAX_TOKENS_PER_CYCLE:
            raise RuntimeError(
                f"Cycle token budget exhausted: {self._total_tokens_this_cycle} / "
                f"{settings.MAX_TOKENS_PER_CYCLE}"
            )

        body: dict = {"model": model, "messages": messages, "temperature": temperature}
        if response_format:
            body["response_format"] = response_format

        client = await self._get_client()
        start = time.monotonic()

        try:
            response = await client.post(
                f"{settings.LLM_ROUTER_URL}/v1/chat/completions",
                json=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {settings.LITELLM_MASTER_KEY}",
                },
            )

            latency_ms = int((time.monotonic() - start) * 1000)

            if response.status_code != 200:
                raise RuntimeError(
                    f"LiteLLM returned {response.status_code}: {response.text[:200]}"
                )

            result = response.json()
            usage = result.get("usage", {})
            input_tokens = usage.get("prompt_tokens", 0)
            output_tokens = usage.get("completion_tokens", 0)
            cost = self._estimate_cost(model, input_tokens, output_tokens)

            self._daily_cost += cost
            self._total_tokens_this_cycle += input_tokens + output_tokens

            self._call_log.append(LLMCall(
                provider=result.get("model", model),
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                latency_ms=latency_ms,
            ))

            logger.info(
                f"LLM [{model}] {input_tokens}+{output_tokens} tokens, "
                f"${cost:.4f}, {latency_ms}ms"
            )

            return self._parse_response(result)

        except httpx.HTTPError as e:
            logger.error(f"LiteLLM HTTP error: {e}")
            raise RuntimeError(f"Failed to reach LiteLLM Proxy: {e}")

    def _parse_response(self, result: dict) -> dict:
        """Extract JSON from LiteLLM's OpenAI-compatible response."""
        choices = result.get("choices", [])
        if not choices:
            raise ValueError("LiteLLM returned no choices")

        text = choices[0].get("message", {}).get("content", "")
        if not text:
            raise ValueError("LiteLLM returned empty content")

        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [l for l in lines[1:] if not l.strip().startswith("```")]
            text = "\n".join(lines)

        try:
            return orjson.loads(text)
        except orjson.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from LiteLLM: {text[:200]}")
            raise ValueError(f"Invalid JSON in LiteLLM response: {e}")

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


llm_client = LLMClient()
