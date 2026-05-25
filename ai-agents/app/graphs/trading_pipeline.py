"""
Trading Pipeline — LangGraph 9-Step StateGraph
===============================================
The full orchestration pipeline. Wires every component together.

Steps:
  1. collect_data      — CCXT + indicators (no LLM)
  2. run_specialists   — 8 parallel LLM calls (4 domains x 2 variants)
  3. contest_filter    — Pick winning variant per domain
  4. meta_decide       — Claude Opus 4.6 reasons and decides
  5. qa_validate       — Claude Sonnet 4.6 pre-trade quality check
  6. human_gate        — Selective approval (LangGraph interrupt_before)
  7. check_risk        — Hardcoded risk engine (no LLM)
  8. execute_trade     — Paper/live order via CCXT
  (9. session_review   — Triggered async after trade closes)

Uses LangGraph interrupt() for human-in-the-loop at step 6.
PostgreSQL checkpointing for crash recovery.
"""

import asyncio
from typing import TypedDict, Annotated

from langgraph.graph import StateGraph, END
from langgraph.types import interrupt, Command
from loguru import logger

from app.config import settings
from app.services.llm_client import llm_client as llm_router
from app.services.market_data import MarketDataService
from app.services.risk_engine import risk_engine
from app.services.sanitizer import sanitize_market_data
from app.services.portfolio import portfolio
from app.services.exchange import exchange_service
from app.agents.specialist_prompts import SPECIALIST_PROMPTS, SPECIALIST_SYSTEM
from app.agents.contest_filter import contest_filter
from app.agents.meta_agent import meta_agent
from app.agents.qa_validator import qa_validator
from app.agents.human_gate import human_gate, ApprovalStatus


# ── Pipeline State ───────────────────────────────────

class TradingState(TypedDict):
    symbol: str
    market_data: dict
    indicators: dict
    specialist_reports: dict        # All 8 variant outputs
    contest_winners: dict           # 4 filtered winning reports
    contest_rankings: dict          # Variant accuracy scores
    meta_decision: dict             # Meta-agent's decision
    qa_verdict: dict                # QA validator result
    revision_count: int             # QA revision loops (max 2)
    risk_decision: dict             # Risk engine verdict
    human_approval: dict            # HITL approval result
    order: dict | None              # Executed order details
    messages: list[str]             # Audit trail


# ── Node Functions ───────────────────────────────────

async def collect_data(state: TradingState) -> dict:
    """Step 1: Fetch market data + calculate indicators. No LLM."""
    symbol = state["symbol"]
    logger.info(f"[collect_data] {symbol}: fetching market data...")

    mds = MarketDataService()
    try:
        analysis = await mds.get_full_analysis(symbol)
    finally:
        await mds.close()

    # Primary indicators from 1H timeframe, fallback to 15M
    indicators = analysis.get("indicators_1h", analysis.get("indicators_15m", {}))
    rsi = indicators.get("rsi")
    atr = indicators.get("atr")
    price = analysis.get("ticker", {}).get("price", 0)
    logger.info(
        f"[collect_data] {symbol}: RSI={f'{rsi:.1f}' if isinstance(rsi, (int, float)) else 'N/A'}, "
        f"ATR={f'{atr:.2f}' if isinstance(atr, (int, float)) else 'N/A'}, "
        f"price=${price or 0:.2f}"
    )

    # Sanitize before any data reaches LLM prompts
    if settings.ENABLE_INPUT_SANITIZATION:
        analysis = sanitize_market_data(analysis)

    return {
        "market_data": analysis,
        "indicators": indicators,
        "messages": state.get("messages", []) + [f"Data collected for {symbol}"],
    }


async def run_specialists(state: TradingState) -> dict:
    """Step 2: Run 8 specialist LLM calls in parallel (4 domains x 2 variants)."""
    symbol = state["symbol"]
    market_data = state["market_data"]
    indicators = state["indicators"]

    logger.info(f"[run_specialists] {symbol}: launching 8 variants...")
    llm_router.reset_cycle_tokens()

    # Build context for prompts
    ticker = market_data.get("ticker", {})
    price_action = {
        "last": ticker.get("price"),
        "bid": ticker.get("bid"),
        "ask": ticker.get("ask"),
        "change_24h": ticker.get("change_24h"),
        "volume_24h": ticker.get("volume_24h"),
    }

    import orjson
    context = {
        "price_action": orjson.dumps(price_action, option=orjson.OPT_INDENT_2).decode(),
        "indicators": orjson.dumps(indicators, option=orjson.OPT_INDENT_2).decode(),
        "orderbook": orjson.dumps(market_data.get("orderbook_analysis", {}), option=orjson.OPT_INDENT_2).decode(),
        # Phase 2 data sources — use placeholders for now
        "news": "No real-time news data yet (Phase 2).",
        "funding_rates": "N/A (Phase 2)",
        "fear_greed": "N/A (Phase 2)",
        "social_signals": "N/A (Phase 2)",
        "exchange_flow": "N/A (Phase 2)",
        "whale_txns": "N/A (Phase 2)",
        "volume_analysis": f"24h volume: ${price_action.get('volume_24h', 'N/A')}",
        "open_interest": "N/A (Phase 2)",
        "dxy": "N/A (Phase 2)",
        "yield_10y": "N/A (Phase 2)",
        "spx_correlation": "N/A (Phase 2)",
        "macro_events": "N/A (Phase 2)",
        "macro_context": "N/A (Phase 2)",
    }

    # Launch all 8 specialist calls in parallel
    async def call_specialist(domain: str, variant: str, prompt_template: str) -> tuple[str, dict]:
        key = f"{domain}_{variant}"
        prompt = prompt_template.format(symbol=symbol, **context)
        messages = [
            {"role": "system", "content": SPECIALIST_SYSTEM},
            {"role": "user", "content": prompt},
        ]
        try:
            result = await llm_router.call(
                provider=settings.SPECIALIST_PROVIDER,
                model=settings.SPECIALIST_MODEL,
                messages=messages,
                temperature=0.2,
            )
            logger.info(f"[specialist] {key}: score={result.get('score')}, bias={result.get('bias')}")
            return key, result
        except Exception as e:
            logger.error(f"[specialist] {key} failed: {e}")
            return key, {"score": 5, "bias": "NEUTRAL", "confidence": 0.3,
                        "key_factors": [f"Error: {str(e)[:100]}"],
                        "reasoning": f"Specialist {key} failed: {e}"}

    tasks = []
    for domain, variants in SPECIALIST_PROMPTS.items():
        for variant, prompt_template in variants.items():
            tasks.append(call_specialist(domain, variant, prompt_template))

    results = await asyncio.gather(*tasks)
    specialist_reports = dict(results)

    logger.info(
        f"[run_specialists] {symbol}: {len(specialist_reports)} reports collected, "
        f"tokens used: {llm_router.get_stats()['cycle_tokens']}"
    )

    return {
        "specialist_reports": specialist_reports,
        "messages": state.get("messages", []) + [f"8 specialists analyzed {symbol}"],
    }


async def filter_contest(state: TradingState) -> dict:
    """Step 3: Contest filter picks winning variant per domain."""
    winners, rankings = contest_filter.filter_winners(state["specialist_reports"])

    logger.info(
        f"[contest_filter] Winners: "
        + ", ".join(f"{d}={r['winner']}" for d, r in rankings.items())
    )

    return {
        "contest_winners": winners,
        "contest_rankings": rankings,
        "messages": state.get("messages", []) + ["Contest filter applied"],
    }


async def meta_decide(state: TradingState) -> dict:
    """Step 4: Meta-agent (Claude Opus) makes THE trading decision."""
    symbol = state["symbol"]
    revision_count = state.get("revision_count", 0)

    # Get QA critique if this is a revision loop
    qa_critique = ""
    if revision_count > 0 and state.get("qa_verdict"):
        qa_critique = state["qa_verdict"].get("critique", "")

    portfolio_state = portfolio.get_stats()
    portfolio_state["max_leverage"] = risk_engine.get_max_leverage()
    recent_trades = portfolio.get_recent_trades(5)

    decision = await meta_agent.decide(
        symbol=symbol,
        specialist_reports=state["contest_winners"],
        contest_rankings=state["contest_rankings"],
        portfolio_state=portfolio_state,
        recent_trades=recent_trades,
        qa_critique=qa_critique,
    )

    return {
        "meta_decision": decision,
        "messages": state.get("messages", []) + [
            f"Meta-agent: {decision.get('action')} "
            f"confidence={decision.get('confidence', 0):.0%}"
            + (f" (revision {revision_count})" if revision_count > 0 else "")
        ],
    }


async def qa_validate(state: TradingState) -> dict:
    """Step 5: QA validator checks the meta-agent's decision."""
    result, needs_revision = await qa_validator.validate_with_revision(
        meta_decision=state["meta_decision"],
        specialist_reports=state["contest_winners"],
        contest_rankings=state["contest_rankings"],
        market_data=state["market_data"],
        portfolio_state=portfolio.get_stats(),
        revision_count=state.get("revision_count", 0),
    )

    new_revision_count = state.get("revision_count", 0)
    if needs_revision:
        new_revision_count += 1

    return {
        "qa_verdict": result,
        "revision_count": new_revision_count,
        "messages": state.get("messages", []) + [
            f"QA verdict: {result.get('verdict')} "
            f"severity={result.get('severity', 'none')}"
        ],
    }


async def human_approval(state: TradingState) -> dict:
    """Step 6: Human-in-the-loop selective gate using LangGraph interrupt."""
    decision = state["meta_decision"]
    risk_dec = state["risk_decision"]

    # Check if human approval is needed
    needs_approval, reason = human_gate.should_require_approval(
        confidence=decision.get("confidence", 0),
        position_size_usd=risk_dec.get("position_size_usd", 0),
        capital=portfolio.capital,
        total_trades=len(portfolio.closed_trades),
    )

    if not needs_approval:
        logger.info(f"[human_gate] Auto-approved: {reason}")
        return {
            "human_approval": {
                "status": "auto_approved",
                "reason": reason,
            },
            "messages": state.get("messages", []) + [f"Human gate: auto-approved ({reason})"],
        }

    # Use LangGraph interrupt to pause the graph
    # This saves state to PostgreSQL and waits for human response
    logger.info(f"[human_gate] Requesting approval: {reason}")

    approval_data = {
        "symbol": state["symbol"],
        "action": decision.get("action"),
        "confidence": decision.get("confidence"),
        "entry_price": decision.get("entry_price"),
        "stop_loss": decision.get("stop_loss"),
        "take_profit": decision.get("take_profit"),
        "position_size_usd": risk_dec.get("position_size_usd"),
        "reasoning": decision.get("reasoning", ""),
        "trigger_reason": reason,
    }

    # LangGraph interrupt — pauses graph, persists state to checkpoint
    human_response = interrupt(approval_data)

    # Graph resumes here after Command(resume=...) from API
    approved = human_response.get("approved", False)
    status = "approved" if approved else "rejected"

    logger.info(f"[human_gate] Human {status}: {human_response.get('note', '')}")

    return {
        "human_approval": {
            "status": status,
            "reason": reason,
            "note": human_response.get("note", ""),
        },
        "messages": state.get("messages", []) + [
            f"Human gate: {status} ({reason})"
        ],
    }


async def check_risk(state: TradingState) -> dict:
    """Step 7: Hardcoded risk engine — NO LLM. Non-negotiable rules."""
    decision = state["meta_decision"]
    symbol = state["symbol"]

    proposal = meta_agent.decision_to_proposal(symbol, decision)
    if not proposal:
        return {
            "risk_decision": {"approved": False, "rejection_reason": "HOLD — no trade"},
            "messages": state.get("messages", []) + ["Risk: skipped (HOLD)"],
        }

    risk_result = risk_engine.evaluate_trade(proposal)

    if risk_result.approved:
        logger.info(
            f"[check_risk] APPROVED: ${risk_result.position_size_usd:.2f} "
            f"(risk: ${risk_result.risk_usd:.2f}, R:R {risk_result.risk_reward_ratio:.1f}:1)"
        )
    else:
        logger.warning(f"[check_risk] REJECTED: {risk_result.rejection_reason}")

    return {
        "risk_decision": {
            "approved": risk_result.approved,
            "position_size_usd": risk_result.position_size_usd,
            "position_size_qty": risk_result.position_size_qty,
            "risk_usd": risk_result.risk_usd,
            "risk_reward_ratio": risk_result.risk_reward_ratio,
            "rejection_reason": risk_result.rejection_reason,
            "warnings": risk_result.warnings,
        },
        "messages": state.get("messages", []) + [
            f"Risk: {'APPROVED' if risk_result.approved else 'REJECTED'} "
            f"{'$' + str(risk_result.position_size_usd) if risk_result.approved else risk_result.rejection_reason}"
        ],
    }


async def execute_trade(state: TradingState) -> dict:
    """Step 8: Place the order via exchange service."""
    decision = state["meta_decision"]
    risk_dec = state["risk_decision"]
    symbol = state["symbol"]

    side = "buy" if decision["action"] == "BUY" else "sell"
    current_price = state["market_data"].get("ticker", {}).get("price", decision["entry_price"])

    order_result = await exchange_service.place_market_order(
        symbol=symbol,
        side=side,
        quantity=risk_dec["position_size_qty"],
        current_price=current_price,
    )

    # Record position in portfolio
    direction = "LONG" if decision["action"] == "BUY" else "SHORT"
    portfolio.open_position(
        symbol=symbol,
        direction=direction,
        entry_price=order_result.price,
        stop_loss=decision["stop_loss"],
        take_profit=decision["take_profit"],
        quantity=risk_dec["position_size_qty"],
        size_usd=risk_dec["position_size_usd"],
        leverage=decision.get("suggested_leverage", 1.0),
        order_id=order_result.order_id,
        meta_reasoning=decision.get("reasoning", ""),
    )

    logger.info(
        f"[execute_trade] ORDER PLACED: {side.upper()} {risk_dec['position_size_qty']:.6f} "
        f"{symbol} @ ${order_result.price:.2f} "
        f"(SL: ${decision['stop_loss']:.2f}, TP: ${decision['take_profit']:.2f}) "
        f"mode={order_result.mode}"
    )

    return {
        "order": {
            "order_id": order_result.order_id,
            "symbol": symbol,
            "side": side,
            "quantity": order_result.price,
            "price": order_result.price,
            "fee": order_result.fee,
            "mode": order_result.mode,
        },
        "messages": state.get("messages", []) + [
            f"Order placed: {side.upper()} {symbol} @ ${order_result.price:.2f}"
        ],
    }


# ── Routing Functions ────────────────────────────────

def route_after_meta(state: TradingState) -> str:
    """Route after meta-agent: HOLD -> END, else -> qa_validate."""
    action = state.get("meta_decision", {}).get("action", "HOLD")
    if action == "HOLD":
        logger.info("[route] Meta says HOLD — ending pipeline")
        return END
    return "qa_validate"


def route_after_qa(state: TradingState) -> str:
    """Route after QA: PASS -> check_risk, REVISE -> meta_decide, BLOCK -> END."""
    verdict = state.get("qa_verdict", {}).get("verdict", "BLOCK")
    revision_count = state.get("revision_count", 0)

    if verdict == "PASS":
        return "check_risk"
    elif verdict == "REVISE" and revision_count <= settings.QA_MAX_REVISIONS:
        logger.info(f"[route] QA REVISE -> back to meta (revision {revision_count})")
        return "meta_decide"
    else:
        logger.warning(f"[route] QA BLOCK or max revisions — ending")
        return END


def route_after_risk(state: TradingState) -> str:
    """Route after risk: APPROVED -> human_approval, REJECTED -> END."""
    if state.get("risk_decision", {}).get("approved"):
        return "human_approval"
    return END


def route_after_human(state: TradingState) -> str:
    """Route after human gate: approved -> execute, else -> END."""
    status = state.get("human_approval", {}).get("status", "rejected")
    if status in ("approved", "auto_approved"):
        return "execute_trade"
    logger.info(f"[route] Human gate {status} — ending pipeline")
    return END


# ── Build the Graph ──────────────────────────────────

def build_trading_graph() -> StateGraph:
    """
    Build the full 9-step trading pipeline as a LangGraph StateGraph.
    Returns compiled graph (call .invoke() to run).
    """
    graph = StateGraph(TradingState)

    # Add nodes
    graph.add_node("collect_data", collect_data)
    graph.add_node("run_specialists", run_specialists)
    graph.add_node("contest_filter", filter_contest)
    graph.add_node("meta_decide", meta_decide)
    graph.add_node("qa_validate", qa_validate)
    graph.add_node("check_risk", check_risk)
    graph.add_node("human_approval", human_approval)
    graph.add_node("execute_trade", execute_trade)

    # Add edges
    graph.set_entry_point("collect_data")
    graph.add_edge("collect_data", "run_specialists")
    graph.add_edge("run_specialists", "contest_filter")
    graph.add_edge("contest_filter", "meta_decide")

    # Conditional: meta -> HOLD(END) or qa_validate
    graph.add_conditional_edges("meta_decide", route_after_meta)

    # Conditional: qa -> PASS(check_risk) or REVISE(meta_decide) or BLOCK(END)
    graph.add_conditional_edges("qa_validate", route_after_qa)

    # Conditional: risk -> APPROVED(human_approval) or REJECTED(END)
    graph.add_conditional_edges("check_risk", route_after_risk)

    # Conditional: human -> approved(execute_trade) or rejected(END)
    graph.add_conditional_edges("human_approval", route_after_human)

    graph.add_edge("execute_trade", END)

    return graph


def compile_trading_graph(checkpointer=None):
    """Compile graph with optional PostgreSQL checkpointer."""
    graph = build_trading_graph()
    return graph.compile(checkpointer=checkpointer)