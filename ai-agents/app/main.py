"""
TradeAI Agent Server — FastAPI + LangGraph Pipeline
====================================================
The entry point. Runs the 9-step trading pipeline on schedule,
monitors exits, and exposes API for signals, status, and HITL approval.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import ORJSONResponse
from loguru import logger
from pydantic import BaseModel

from app.config import settings
from app.services.risk_engine import risk_engine
from app.services.portfolio import portfolio
from app.services.exchange import exchange_service
from app.services.llm_client import llm_client as llm_router
from app.agents.contest_filter import contest_filter
from app.agents.human_gate import human_gate
from app.graphs.trading_pipeline import compile_trading_graph


# ── State ────────────────────────────────────────────

_graph = None
_scanner_task: asyncio.Task | None = None
_exit_monitor_task: asyncio.Task | None = None
_latest_signals: dict[str, dict] = {}


# ── Background Tasks ─────────────────────────────────

async def scan_all_symbols():
    """Run the trading pipeline on every symbol."""
    for symbol in settings.SYMBOLS:
        try:
            logger.info(f"--- SCAN START: {symbol} ---")
            initial_state = {
                "symbol": symbol,
                "market_data": {},
                "indicators": {},
                "specialist_reports": {},
                "contest_winners": {},
                "contest_rankings": {},
                "meta_decision": {},
                "qa_verdict": {},
                "revision_count": 0,
                "risk_decision": {},
                "human_approval": {},
                "order": None,
                "messages": [],
            }

            # Run the full pipeline
            config = {"configurable": {"thread_id": f"scan-{symbol}"}}
            result = await _graph.ainvoke(initial_state, config=config)

            # Store latest signal
            _latest_signals[symbol] = {
                "symbol": symbol,
                "action": result.get("meta_decision", {}).get("action", "HOLD"),
                "confidence": result.get("meta_decision", {}).get("confidence", 0),
                "entry_price": result.get("meta_decision", {}).get("entry_price"),
                "stop_loss": result.get("meta_decision", {}).get("stop_loss"),
                "take_profit": result.get("meta_decision", {}).get("take_profit"),
                "regime": result.get("meta_decision", {}).get("regime"),
                "reasoning": result.get("meta_decision", {}).get("reasoning", ""),
                "qa_verdict": result.get("qa_verdict", {}).get("verdict"),
                "risk_approved": result.get("risk_decision", {}).get("approved"),
                "human_status": result.get("human_approval", {}).get("status"),
                "order": result.get("order"),
                "audit_trail": result.get("messages", []),
            }

            logger.info(f"--- SCAN COMPLETE: {symbol} ---")

        except Exception as e:
            logger.error(f"Scan failed for {symbol}: {e}")


async def monitor_exits():
    """Check open positions for SL/TP hits every minute."""
    if not portfolio.open_positions:
        return

    symbols = [p.symbol for p in portfolio.open_positions]
    prices = await exchange_service.get_prices(symbols)
    portfolio.update_unrealized_pnl(prices)

    exits = portfolio.check_exits(prices)
    for symbol, exit_price, reason in exits:
        trade = portfolio.close_position(symbol, exit_price, reason)
        if trade:
            risk_engine.record_trade_result(trade.pnl, symbol)
            logger.info(f"EXIT: {symbol} {reason} @ ${exit_price:.2f} PnL=${trade.pnl:.2f}")


async def scanner_loop():
    """Background loop: scan all symbols every SCAN_INTERVAL_SECONDS."""
    while True:
        try:
            await scan_all_symbols()
        except Exception as e:
            logger.error(f"Scanner loop error: {e}")
        await asyncio.sleep(settings.SCAN_INTERVAL_SECONDS)


async def exit_monitor_loop():
    """Background loop: check exits every 60 seconds."""
    while True:
        try:
            await monitor_exits()
        except Exception as e:
            logger.error(f"Exit monitor error: {e}")
        await asyncio.sleep(60)


# ── Lifespan ─────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _graph, _scanner_task, _exit_monitor_task

    # Enable tracing before any LLM calls
    from app.services.tracing import setup_tracing
    setup_tracing()

    logger.info("TradeAI Agent starting...")
    logger.info(f"Symbols: {settings.SYMBOLS}")
    logger.info(f"Mode: {'PAPER' if settings.EXCHANGE_SANDBOX else 'LIVE'}")
    logger.info(f"Capital: ${settings.STARTING_CAPITAL}")
    logger.info(f"HITL: {'enabled' if settings.HITL_ENABLED else 'disabled'}")

    # Set up PostgreSQL checkpointer for LangGraph state persistence
    checkpointer = None
    _pg_cm = None
    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        _pg_cm = AsyncPostgresSaver.from_conn_string(settings.POSTGRES_URL)
        checkpointer = await _pg_cm.__aenter__()
        await checkpointer.setup()
        logger.info("PostgreSQL checkpointer connected (pipeline state will survive restarts)")
    except Exception as e:
        _pg_cm = None
        logger.warning(f"PostgreSQL checkpointer unavailable, using in-memory: {e}")

    # Compile LangGraph pipeline with checkpointer
    _graph = compile_trading_graph(checkpointer=checkpointer)
    logger.info("LangGraph pipeline compiled")

    # Start background tasks
    _scanner_task = asyncio.create_task(scanner_loop())
    _exit_monitor_task = asyncio.create_task(exit_monitor_loop())
    logger.info(f"Scanner started (interval: {settings.SCAN_INTERVAL_SECONDS}s)")

    yield

    # Shutdown
    logger.info("Shutting down...")
    if _scanner_task:
        _scanner_task.cancel()
    if _exit_monitor_task:
        _exit_monitor_task.cancel()
    await exchange_service.close()
    await llm_router.close()
    if _pg_cm:
        try:
            await _pg_cm.__aexit__(None, None, None)
            logger.info("PostgreSQL checkpointer connection closed")
        except Exception:
            pass


# ── FastAPI App ──────────────────────────────────────

app = FastAPI(
    title="TradeAI Agent",
    version="3.0.0",
    description="Multi-agent AI trading system with LLM-driven decisions",
    lifespan=lifespan,
    default_response_class=ORJSONResponse,
)


# ── Health & Status ──────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "mode": "paper" if settings.EXCHANGE_SANDBOX else "live",
        "symbols": settings.SYMBOLS,
        "llm_stats": llm_router.get_stats(),
    }


@app.get("/status")
async def status():
    return {
        "portfolio": portfolio.get_stats(),
        "risk": risk_engine.get_status(),
        "contest_rankings": contest_filter.get_rankings(),
        "llm": llm_router.get_stats(),
        "hitl_pending": human_gate.get_pending(),
    }


# ── Signals ──────────────────────────────────────────

@app.get("/signals")
async def get_signals():
    """Latest signal per symbol with reasoning."""
    return {"signals": _latest_signals}


@app.get("/signals/{symbol}")
async def get_signal(symbol: str):
    """Detailed signal for a specific symbol."""
    signal = _latest_signals.get(symbol)
    if not signal:
        raise HTTPException(404, f"No signal for {symbol}")
    return signal


# ── Trades ───────────────────────────────────────────

@app.get("/trades")
async def get_trades():
    """Trade history with outcomes."""
    return {
        "open": [
            {
                "symbol": p.symbol,
                "direction": p.direction,
                "entry": p.entry_price,
                "stop_loss": p.stop_loss,
                "take_profit": p.take_profit,
                "unrealized_pnl": round(p.unrealized_pnl, 2),
            }
            for p in portfolio.open_positions
        ],
        "closed": portfolio.get_recent_trades(20),
    }


# ── Manual Scan ──────────────────────────────────────

@app.post("/scan")
async def trigger_scan():
    """Trigger an immediate scan of all symbols."""
    asyncio.create_task(scan_all_symbols())
    return {"status": "scan_triggered", "symbols": settings.SYMBOLS}


@app.post("/scan/{symbol}")
async def trigger_scan_symbol(symbol: str):
    """Trigger scan for a specific symbol."""
    if symbol not in settings.SYMBOLS:
        raise HTTPException(400, f"{symbol} not in watched symbols: {settings.SYMBOLS}")

    async def scan_one():
        initial_state = {
            "symbol": symbol,
            "market_data": {},
            "indicators": {},
            "specialist_reports": {},
            "contest_winners": {},
            "contest_rankings": {},
            "meta_decision": {},
            "qa_verdict": {},
            "revision_count": 0,
            "risk_decision": {},
            "human_approval": {},
            "order": None,
            "messages": [],
        }
        config = {"configurable": {"thread_id": f"manual-{symbol}"}}
        await _graph.ainvoke(initial_state, config=config)

    asyncio.create_task(scan_one())
    return {"status": "scan_triggered", "symbol": symbol}


# ── Human-in-the-Loop Endpoints ──────────────────────

class ApprovalBody(BaseModel):
    approved: bool
    note: str = ""


@app.get("/approvals")
async def get_pending_approvals():
    """Get all pending trade approvals waiting for human decision."""
    return {"pending": human_gate.get_pending()}


@app.post("/approve/{trade_id}")
async def approve_trade(trade_id: str, body: ApprovalBody):
    """Approve or reject a pending trade, then resume the LangGraph pipeline."""
    result = human_gate.resolve(trade_id, body.approved, body.note)
    if not result:
        raise HTTPException(404, f"No pending approval for {trade_id}")

    # Resume the paused LangGraph pipeline with the human decision
    if _graph:
        try:
            from langgraph.types import Command
            config = {"configurable": {"thread_id": f"scan-{result.symbol}"}}
            await _graph.ainvoke(
                Command(resume={"approved": body.approved, "note": body.note}),
                config=config,
            )
            logger.info(f"Pipeline resumed for {result.symbol} (approved={body.approved})")
        except Exception as e:
            logger.error(f"Failed to resume pipeline for {trade_id}: {e}")

    return {
        "trade_id": trade_id,
        "status": result.status.value,
        "note": result.human_note,
    }


# ── Config & Debug ───────────────────────────────────

@app.get("/config")
async def get_config():
    """Current risk + trading configuration."""
    return {
        "risk": {
            "max_risk_per_trade": settings.MAX_RISK_PER_TRADE,
            "max_daily_loss": settings.MAX_DAILY_LOSS,
            "max_drawdown": settings.MAX_TOTAL_DRAWDOWN,
            "max_positions": settings.MAX_OPEN_POSITIONS,
            "min_risk_reward": settings.MIN_RISK_REWARD,
            "min_confidence": settings.MIN_CONFIDENCE,
            "cooldown_minutes": settings.COOLDOWN_AFTER_LOSS_MINUTES,
        },
        "leverage": {
            "current_max": risk_engine.get_max_leverage(),
            "tier1": settings.MAX_LEVERAGE_INITIAL,
            "tier2": f"{settings.MAX_LEVERAGE_TIER2}x (needs {settings.TIER2_TRADE_THRESHOLD} wins)",
            "tier3": f"{settings.MAX_LEVERAGE_TIER3}x (needs {settings.TIER3_TRADE_THRESHOLD} wins)",
        },
        "hitl": {
            "enabled": settings.HITL_ENABLED,
            "auto_above": settings.HITL_AUTO_EXECUTE_ABOVE,
            "approval_timeout": settings.HITL_APPROVAL_TIMEOUT_SECONDS,
            "first_n_trades": settings.HITL_FIRST_N_TRADES,
        },
        "models": {
            "meta_agent": f"{settings.META_AGENT_PROVIDER}/{settings.META_AGENT_MODEL}",
            "specialists": f"{settings.SPECIALIST_PROVIDER}/{settings.SPECIALIST_MODEL}",
            "qa_validator": f"{settings.QA_VALIDATOR_PROVIDER}/{settings.QA_VALIDATOR_MODEL}",
            "session_reviewer": f"{settings.SESSION_REVIEWER_PROVIDER}/{settings.SESSION_REVIEWER_MODEL}",
        },
        "scan_interval": settings.SCAN_INTERVAL_SECONDS,
        "symbols": settings.SYMBOLS,
    }


@app.get("/agents/reports")
async def get_agent_reports():
    """Latest specialist + QA reports from last scan."""
    return {
        symbol: {
            "meta_decision": sig.get("action"),
            "confidence": sig.get("confidence"),
            "qa_verdict": sig.get("qa_verdict"),
            "reasoning": sig.get("reasoning", "")[:500],
            "audit_trail": sig.get("audit_trail", []),
        }
        for symbol, sig in _latest_signals.items()
    }


# ── Entry Point ──────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.PORT,
        log_level=settings.LOG_LEVEL.lower(),
        reload=False,
    )