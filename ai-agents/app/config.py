"""
TradeAI Agent Configuration
===========================
All settings from environment. Capital protection defaults.
Based on context.txt: "Loss prevention is more important than profit."

v3 additions: progressive leverage, multi-LLM agent roles, budget/rate
limits, contest filters, reflection scheduler, and working-memory TTL.
"""

from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # ── Server ────────────────────────────────────────────
    PORT: int = 8025
    LOG_LEVEL: str = "INFO"

    # ── LLM Routing (LiteLLM Proxy) ──────────────────────────
    LLM_ROUTER_URL: str = "http://localhost:8080"  # LiteLLM Proxy service
    LITELLM_MASTER_KEY: str = "sk-litellm-dev"    # Must match LITELLM_MASTER_KEY in llm-router
    ANTHROPIC_API_KEY: Optional[str] = None      # Not used — LiteLLM handles it
    OPENAI_API_KEY: Optional[str] = None         # Not used — LiteLLM handles it
    GOOGLE_API_KEY: Optional[str] = None         # Not used — LiteLLM handles it

    # ── Exchange (Bybit - prop firm compatible, global access) ──
    EXCHANGE_ID: str = "bybit"
    EXCHANGE_API_KEY: Optional[str] = None
    EXCHANGE_SECRET: Optional[str] = None
    EXCHANGE_SANDBOX: bool = True                # PAPER MODE by default

    # ── Trading pairs to monitor ──────────────────────────
    SYMBOLS: list[str] = ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    TIMEFRAME: str = "1h"                        # Primary analysis timeframe
    FAST_TIMEFRAME: str = "15m"                  # Entry timing

    # ── RISK MANAGEMENT (Non-negotiable) ──────────────────
    # These are HARD LIMITS. The system stops if breached.
    STARTING_CAPITAL: float = 500.0              # Start small, prove it works
    MAX_RISK_PER_TRADE: float = 0.01             # 1% of capital per trade
    MAX_DAILY_LOSS: float = 0.03                 # 3% daily drawdown = stop trading
    MAX_TOTAL_DRAWDOWN: float = 0.10             # 10% total drawdown = full stop
    MAX_OPEN_POSITIONS: int = 3                  # Never overexposed
    MIN_RISK_REWARD: float = 2.0                 # Only take 1:2+ R:R trades
    MAX_POSITION_PCT: float = 0.10               # Max 10% of capital in one trade
    DAILY_PROFIT_TARGET: float = 50.0            # $10-100 target, aim for middle

    # ── Signal thresholds ─────────────────────────────────
    MIN_CONFIDENCE: float = 0.70                 # Only trade 70%+ confidence signals
    COOLDOWN_AFTER_LOSS_MINUTES: int = 60        # Wait 1hr after a loss (anti-revenge)

    # ── Progressive Leverage ──────────────────────────────
    # Leverage unlocks in tiers only when track record is earned.
    MAX_LEVERAGE_INITIAL: float = 1.0            # Default — no leverage until proven
    MAX_LEVERAGE_TIER2: float = 2.0              # Unlocked after 20 wins at 55% WR
    MAX_LEVERAGE_TIER3: float = 3.0              # Unlocked after 50 wins at 55% WR
    TIER2_TRADE_THRESHOLD: int = 20              # Winning trades needed for 2x
    TIER3_TRADE_THRESHOLD: int = 50              # Winning trades needed for 3x
    TIER_WIN_RATE_REQUIRED: float = 0.55         # Minimum win rate to unlock next tier

    # ── LLM Agent Role Assignments ────────────────────────
    # Each role pinned to the strongest suitable frontier model.
    # Cost justified: one prevented bad trade pays for a month of API costs.
    META_AGENT_MODEL: str = "claude-opus-4-6"
    META_AGENT_PROVIDER: str = "anthropic"       # #1 financial reasoning (87.82%)

    SPECIALIST_MODEL: str = "gpt-4.1-2025-04-14"
    SPECIALIST_PROVIDER: str = "openai"          # Best structured JSON output

    QA_VALIDATOR_MODEL: str = "claude-sonnet-4-6"
    QA_VALIDATOR_PROVIDER: str = "anthropic"     # Contradiction detection, logic checks

    SESSION_REVIEWER_MODEL: str = "gemini-2.5-pro-preview-06-05"
    SESSION_REVIEWER_PROVIDER: str = "google"    # Native Google Search for real-time data

    REFLECTION_MODEL: str = "claude-opus-4-6"
    REFLECTION_PROVIDER: str = "anthropic"       # Deep weekly analysis needs strongest

    # ── LLM Budget and Rate Limits ────────────────────────
    LLM_DAILY_BUDGET_USD: float = 50.0           # Max USD spend across all agents/day
    LLM_MAX_RPM: int = 60                        # Requests-per-minute across all models
    QA_MAX_REVISIONS: int = 2                    # Max QA revision loops before block

    # ── Contest Filter Settings ───────────────────────────
    # ContestTrade-inspired: competing specialist variants scored on accuracy.
    CONTEST_ACCURACY_WEIGHT: float = 0.6         # Weight for prediction accuracy
    CONTEST_QUALITY_WEIGHT: float = 0.4          # Weight for analysis quality
    CONTEST_HISTORY_WINDOW: int = 20             # Last N trades for scoring

    # ── Reflection Settings ───────────────────────────────
    REFLECTION_SCHEDULE: str = "weekly"           # "daily" | "weekly"
    REFLECTION_MIN_TRADES: int = 10              # Min closed trades before reflection

    # ── Memory Settings ───────────────────────────────────
    # FinMem-inspired layered memory for agent context.
    MEMORY_WORKING_TTL_SECONDS: int = 3600       # 1-hour TTL for working memory (Redis)
    MEMORY_SIMILAR_TRADES_K: int = 3             # Top-K similar past trades to recall

    # ── Production Safety (from ai_tech.txt best practices) ──
    MAX_TOKENS_PER_CYCLE: int = 50000           # Token budget per scan cycle
    AGENT_TIMEOUT_SECONDS: int = 30             # Max time per LLM call
    ENABLE_INPUT_SANITIZATION: bool = True      # Sanitize all LLM inputs
    ENABLE_TRACE_LOGGING: bool = True           # LangSmith/Langfuse tracing
    TRACE_PROVIDER: str = "langsmith"           # "langsmith" | "langfuse"
    LANGSMITH_API_KEY: Optional[str] = None
    LANGSMITH_PROJECT: str = "tradeai-v3"

    # ── Human-in-the-Loop (selective gate) ─────────────────
    # Industry standard 2026: auto-execute high confidence, escalate edge cases.
    # Uses LangGraph interrupt_before + PostgreSQL checkpointing.
    HITL_ENABLED: bool = True                   # Enable human approval gate
    HITL_AUTO_EXECUTE_ABOVE: float = 0.80       # Auto-execute if confidence > 80%
    HITL_REQUIRE_APPROVAL_ABOVE: float = 0.70   # Require approval if 70-80%
    HITL_APPROVAL_TIMEOUT_SECONDS: int = 300    # 5min timeout, then auto-reject
    HITL_LARGE_POSITION_PCT: float = 0.05       # Require approval if > 5% of capital
    HITL_FIRST_N_TRADES: int = 20               # Require approval for first 20 trades
    HITL_WEBHOOK_URL: Optional[str] = None      # Slack/Telegram webhook for notifications

    # ── Infrastructure ────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    POSTGRES_URL: str = "postgresql://tradeai:tradeai123@localhost:5433/tradeai"

    # ── Scan interval ─────────────────────────────────────
    SCAN_INTERVAL_SECONDS: int = 300             # Check markets every 5 minutes

    model_config = {"env_file": "../.env", "env_prefix": "AGENT_", "extra": "ignore"}

    def model_post_init(self, __context):
        """Fall back to non-prefixed env vars for API keys."""
        import os
        if not self.OPENAI_API_KEY:
            self.OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
        if not self.ANTHROPIC_API_KEY:
            self.ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
        if not self.GOOGLE_API_KEY:
            self.GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")


settings = Settings()