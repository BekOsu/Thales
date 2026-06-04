# Thales

Production-grade algorithmic trading platform built around multi-agent LLM systems, ensemble ML inference, and real-time arbitrage detection. Demonstrates end-to-end AI/ML engineering: model training pipelines, gRPC inference servers, autonomous agent orchestration with risk controls, and a polyglot microservices architecture (Go, Python, Rust, Next.js).

Named after **Thales of Miletus** (c. 624–548 BC), the first person in recorded history to execute a financial derivative: he predicted a large olive harvest using astronomical observation, locked contracts on all olive presses at low prices before the season, then rented them at peak demand — extracting profit from a market imbalance he had measured before others could.

---

## Core AI/ML Engineering

### Multi-Agent LLM System (`ai-agents/` + `hermes.yaml`)

Two layers of agent architecture operating together:

**Layer 1 — Internal pipeline (`ai-agents/`)**
Six specialized agents operating in sequence:

- **Meta-agent** — routes market context to the appropriate specialist
- **Specialist agents** — domain-specific prompts per asset class and strategy type
- **Contest filter** — filters low-confidence signals before downstream processing
- **QA validator** — validates agent output against schema and business rules
- **Session reviewer** — accumulates intra-session trade history to prevent overtrading
- **Human-in-the-loop gate** — mandatory approval step before any order reaches the execution engine

Risk engine enforces hard limits per trade: maximum position size, maximum daily loss, maximum drawdown.

**Layer 2 — Hermes AI gateway (external shared service, port 8200)**
The orchestrator calls `SyncHermesYAML()` on startup to register Thales tools and named agents with Hermes, a self-hosted LiteLLM-based AI gateway. Hermes provides:

- **LLM proxy** — failover chain: Anthropic → OpenAI → Groq, with semantic caching and per-project virtual keys (no raw provider keys in Thales)
- **Tool registry** — three tools auto-registered from `hermes.yaml`: `market_data.get_price`, `trend_engine.predict`, `execution_engine.place_order`
- **Named agent routing via Dify** — two agents with visual-workflow HITL support:
  - `shannon` — signal analyst chatbot (Dify chat mode)
  - `gauss` — lead quant with human-approval workflow (Dify workflow mode)
- **Persistent memory** — Mem0 + Qdrant vector store for cross-session trade context

### ML Inference Pipeline (`trend-engine/`)
LSTM + XGBoost ensemble trained on 130+ technical indicators (pandas-ta). Served over gRPC with a target inference latency of under 300ms.

- Sequence model (LSTM) captures temporal price patterns across multiple timeframes
- Gradient boosting model (XGBoost) classifies regime from indicator features
- Ensemble output: `BUY` / `SELL` / `HOLD` with confidence score
- gRPC server with Protobuf-defined interface — orchestrator calls it at `/api/v1/trading/signals/:symbol`

### Arbitrage Detection (`arbitrage-scanner/`)
Three concurrent scanners in Go, all publishing to a Redis Streams event bus (`arbitrage:stream`):

- **Cross-exchange** — monitors price deltas across multiple venues, net of maker/taker/withdrawal fees
- **Triangular** — detects circular paths (e.g. BTC → ETH → USDT → BTC) within a single exchange
- **Funding rate** — identifies cash-and-carry opportunities between spot and perpetual futures

Detection target: under 100ms end-to-end.

---

## Highlights

- Sub-100ms arbitrage detection across three opportunity types
- LSTM + XGBoost ensemble inference under 300ms via gRPC
- Multi-agent LLM pipeline with confidence filtering, risk controls, and human approval gate
- Paper trading graduation system — Sharpe > 1.5, 50+ trades, win rate > 45%, max drawdown < 20%
- 11-service polyglot stack (Go, Python 3.12, Rust, Next.js 15) wired over gRPC, Redis Streams, REST, and WebSocket
- Single-command startup: `make up`

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  Frontend  Next.js 15 · :3000                                   │
│  Market data · ML signals · Arbitrage stream · Portfolio        │
└──────────────────────────┬──────────────────────────────────────┘
                           │ REST
┌──────────────────────────▼──────────────────────────────────────┐
│  Kong API Gateway  :8000                                        │
│  JWT validation (Keycloak RS256) · rate limiting · routing      │
└──────────────────────────┬──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│  Orchestrator  Go · :8000                                       │
│  API routing · auth headers · credit deduction · gRPC client    │
│  SyncHermesYAML() — registers tools + agents with Hermes        │
└────────┬──────────────┬────────────────┬───────────────┬────────┘
         │ gRPC         │ Redis Streams   │ REST          │ HTTP
         ▼              ▼                 ▼               ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────────────────┐
│ Trend Engine │ │  Arbitrage   │ │ Market Data  │ │  Hermes  :8200         │
│ Python :8001 │ │  Scanner     │ │  Go :8003    │ │  AI Gateway            │
│       :50051 │ │  Go :8081    │ │              │ │                        │
│              │ │              │ │  Binance WS  │ │  LiteLLM proxy         │
│ LSTM+XGBoost │ │ Cross-exch.  │ │  Alpha Vant. │ │  Anthropic→OpenAI→Groq │
│ <300ms infer.│ │ Triangular   │ │  Capital.com │ │  Tool registry         │
│              │ │ Funding rate │ │  Finnhub     │ │  Dify agent routing    │
└──────────────┘ └──────┬───────┘ └──────┬───────┘ │  Mem0 + Qdrant memory │
                        │ XADD            │ write    │  shannon · gauss      │
┌───────────────┐       │                 │          └────────────────────────┘
│  AI Agents    │       ▼                 ▼
│ Python :8025  │ ┌──────────────────────────────┐
│               │ │  Redis :6379                 │
│ 6-agent loop  │ │  Price cache + Streams       │
│ HITL gate     │ └──────────────────────────────┘
│ Risk engine   │
│ Bybit sandbox │ ┌──────────────────────────────┐
└───────────────┘ │  TimescaleDB :5432           │
                  │  OHLCV · signals · arbitrage │
                  │  portfolio · backtests        │
                  └──────────────────────────────┘
```

---

## Services

| Service | Language | Port | Purpose | Latency target |
|---|---|---|---|---|
| **frontend** | Next.js 15 | 3000 | Trading dashboard | — |
| **orchestrator** | Go 1.22+ | 8000 | API gateway, auth, credits | <5ms |
| **arbitrage-scanner** | Go 1.22+ | 8081 | Cross-exchange + triangular + funding-rate detection | <100ms |
| **market-data** | Go 1.22+ | 8003 | Real-time price collectors (6 sources) | <50ms |
| **trend-engine** | Python 3.12+ | 8001 / 50051 | LSTM + XGBoost ML signals over gRPC | <300ms |
| **ai-agents** | Python 3.12+ | 8025 | LLM trading loop + risk engine + HITL gate | — |
| **backtesting-engine** | Python 3.12+ | 8082 | VectorBT strategy backtesting REST API | — |
| **paper-trading** | Python 3.12+ | 8083 | Graduation service — performance evaluation | — |
| **execution-engine** | Rust | 8090 | Ultra-low-latency order placement (Bybit sandbox) | <5ms |
| **timescaledb** | PostgreSQL 16 | 5432 | Time-series trading data | — |
| **redis** | Redis 7 | 6379 | Price cache + pub/sub + Streams | — |

---

## Tech Stack

### Backend — Go
- **Go 1.22+** — orchestrator, arbitrage-scanner, market-data
- **Gin** — HTTP router
- **go-redis/v9** — Redis client
- **lib/pq** — PostgreSQL driver (parameterized queries only)
- **grpc** — gRPC client (orchestrator → trend-engine)
- **gorilla/websocket** — exchange WebSocket connections
- **prometheus/client_golang** — metrics

### Backend — Python
- **Python 3.12+** — trend-engine, ai-agents, backtesting-engine, paper-trading
- **FastAPI + uvicorn** — async HTTP servers
- **grpcio** — gRPC server (trend-engine)
- **TensorFlow 2.x** — LSTM sequence models
- **XGBoost 2.x** — gradient boosting ensemble
- **pandas-ta** — 130+ technical indicators
- **VectorBT** — vectorized backtesting (MA crossover, RSI, Bollinger)
- **ccxt** — 100+ exchange connectors (Bybit, Binance)
- **anthropic / openai / langchain** — LLM trading agents

### Backend — Rust
- **Tokio** — async runtime for the execution engine
- **<5ms order placement target**

### Frontend
- **Next.js 15** App Router + React 19
- **TypeScript** strict mode
- **Tailwind CSS 4**
- **TradingView Lightweight Charts v4** — candlestick charts
- **Server-Sent Events** — real-time arbitrage stream

### Infrastructure
- **TimescaleDB** — PostgreSQL extension for time-series OHLCV data
- **Redis Streams** — `arbitrage:stream` real-time event bus
- **Docker Compose** — single-command startup (`make up`)
- **gRPC + Protobuf** — orchestrator ↔ trend-engine
- **Kong 3.7** — API gateway with Keycloak RS256 JWT validation
- **Keycloak 25** — RS256 JWT issuance and identity management
- **Hermes** (shared, `~/projects/hermes/`) — self-hosted AI gateway built on LiteLLM; Thales registers tools and Dify agent routes via `hermes.yaml` on startup; provides semantic caching, per-project virtual keys, and Mem0 persistent memory

### Market Data Sources

| Source | Asset class | Notes |
|---|---|---|
| Binance WebSocket | Crypto | No API key required |
| Alpha Vantage | Stocks | 25 calls/day free tier |
| Capital.com | CFDs (crypto, FX, indices) | API key required |
| Finnhub | Stocks + crypto | API key required |
| Twelve Data | Stocks + crypto | API key required |
| Alpaca | US stocks | API key required |

---

## Quick Start

```bash
# Start Thales
git clone <repo>
cd thales
cp .env.example .env   # add API keys (Binance works without a key)
make up                # brings all 11 services up
open http://localhost:3000
```

Health check:
```bash
curl http://localhost:8000/health
```

**Optional — global shared services (Keycloak + Kong + Hermes):**
```bash
cd ~/projects/keycloak && docker compose up -d
cd ~/projects/kong && ./scripts/sync-keycloak-key.sh && docker compose up -d
cd ~/projects/hermes && docker compose up -d
```
When not running, the orchestrator falls back to demo headers (`X-User-ID: demo-user`) and skips Hermes tool/agent registration.

---

## API Reference

Base URL: `http://localhost:8000`

### Market Data
```
GET /api/v1/trading/market/:symbol           Current price
GET /api/v1/trading/market/:symbol/ohlcv     Historical OHLCV candles
```

### ML Trend Signals
```
GET /api/v1/trading/signals/:symbol          BUY/SELL/HOLD signal (LSTM + XGBoost)
GET /api/v1/trading/signals/history          Signal history
GET /api/v1/trading/indicators/:symbol       130+ technical indicators
```

### Arbitrage
```
GET /api/v1/trading/arbitrage/opportunities  Active opportunities
GET /api/v1/trading/arbitrage/active         SSE real-time stream
```

### Portfolio
```
GET  /api/v1/trading/portfolio               Portfolio state
POST /api/v1/trading/portfolio/trade         Execute paper trade
GET  /api/v1/trading/portfolio/performance   Performance metrics
```

### Backtesting
```
POST /api/v1/trading/backtest                Submit backtest run
GET  /api/v1/trading/backtest/:id            Get result
GET  /api/v1/trading/backtest/history        Run history
```

### System
```
GET /health    Service health
GET /metrics   Prometheus metrics
```

---

## Environment Variables

Copy `.env.example` to `.env`. Every variable has a safe default — Binance data works with zero config.

| Variable | Default | Description |
|---|---|---|
| `AGENT_ANTHROPIC_API_KEY` | — | Claude API key for ai-agents |
| `AGENT_OPENAI_API_KEY` | — | OpenAI API key for ai-agents |
| `AGENT_GOOGLE_API_KEY` | — | Gemini API key for ai-agents |
| `AGENT_EXCHANGE_SANDBOX` | `true` | Paper mode — do not disable |
| `HERMES_URL` | `http://hermes:8200` | Hermes AI gateway URL |
| `HERMES_VIRTUAL_KEY` | `sk-hermes-thales-dev` | Per-project key — Hermes holds raw provider keys |
| `BINANCE_ENABLED` | `true` | Public data, no key needed |
| `ALPHA_VANTAGE_API_KEY` | — | Free: 25 calls/day |
| `CAPITAL_CST` | — | Capital.com session token |
| `NEXT_PUBLIC_ORCHESTRATOR_URL` | `http://localhost:8000` | Frontend API base URL |

---

## Database Schema

TimescaleDB auto-initializes from `shared/init.sql` on first boot.

| Table | Type | Description |
|---|---|---|
| `market_data` | hypertable | OHLCV candles (time-series optimized) |
| `trading_signals` | table | ML signal history |
| `arbitrage_opportunities` | table | Detected arbitrage events |
| `portfolios` | table | Paper trading portfolios |
| `positions` | table | Open positions |
| `trades` | table | Executed trade log |
| `backtest_results` | table | Backtesting run results |
| `portfolio_snapshots` | hypertable | Portfolio value over time |

---

## Makefile Commands

```bash
make up            # start all services (detached)
make down          # stop all services
make build         # rebuild Docker images
make logs          # follow all service logs
make ps            # show service status
make test          # run all tests (Go + Python)
make dev-frontend  # Next.js dev mode (hot reload)
make shell-db      # psql into TimescaleDB
make shell-redis   # redis-cli
make clean         # stop + remove volumes
```

---

## Development

### Proto generation (required before first build)
```bash
cd trend-engine && bash generate_proto.sh
```

### Run services individually
```bash
# Go
cd orchestrator && go run cmd/server/main.go

# Python
cd trend-engine
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python -m src.main
```

### Tests
```bash
make test
# or per service:
cd orchestrator && go test ./...
cd trend-engine && pytest tests/ -v
```
