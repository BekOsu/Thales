-- Trading Tool Database Schema
-- TimescaleDB (PostgreSQL + Time-series extension)

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ============================================================================
-- MARKET DATA TABLES
-- ============================================================================

-- OHLCV candle data (time-series optimized)
CREATE TABLE IF NOT EXISTS market_data (
    time TIMESTAMPTZ NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    exchange VARCHAR(20) NOT NULL,
    open NUMERIC(18, 8) NOT NULL,
    high NUMERIC(18, 8) NOT NULL,
    low NUMERIC(18, 8) NOT NULL,
    close NUMERIC(18, 8) NOT NULL,
    volume NUMERIC(18, 8) NOT NULL,
    PRIMARY KEY (time, symbol, exchange)
);

-- Convert to hypertable for time-series optimization
SELECT create_hypertable('market_data', 'time', if_not_exists => TRUE);

-- Indexes for fast queries
CREATE INDEX IF NOT EXISTS idx_market_symbol ON market_data (symbol, time DESC);
CREATE INDEX IF NOT EXISTS idx_market_exchange ON market_data (exchange, time DESC);

-- ============================================================================
-- TRADING SIGNALS TABLES
-- ============================================================================

-- Trading signals from ML models
CREATE TABLE IF NOT EXISTS trading_signals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id VARCHAR(100) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    signal_type VARCHAR(10) NOT NULL,  -- BUY, SELL, HOLD
    confidence NUMERIC(5, 4) NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    model_name VARCHAR(50) NOT NULL,
    indicators JSONB,  -- Technical indicator values
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_signals_user ON trading_signals (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON trading_signals (symbol, created_at DESC);

-- ============================================================================
-- ARBITRAGE TABLES
-- ============================================================================

-- Arbitrage opportunities
CREATE TABLE IF NOT EXISTS arbitrage_opportunities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol VARCHAR(20) NOT NULL,
    buy_exchange VARCHAR(20) NOT NULL,
    sell_exchange VARCHAR(20) NOT NULL,
    buy_price NUMERIC(18, 8) NOT NULL,
    sell_price NUMERIC(18, 8) NOT NULL,
    spread_percent NUMERIC(5, 4) NOT NULL,
    profit_after_fees NUMERIC(5, 4) NOT NULL,
    detected_at TIMESTAMPTZ DEFAULT NOW(),
    expired_at TIMESTAMPTZ,  -- TTL: 60 seconds
    executed BOOLEAN DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_arb_active ON arbitrage_opportunities
    (symbol, detected_at DESC) WHERE expired_at IS NULL;

-- ============================================================================
-- PORTFOLIO & TRADING TABLES
-- ============================================================================

-- User portfolios (paper trading)
CREATE TABLE IF NOT EXISTS portfolios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id VARCHAR(100) NOT NULL UNIQUE,
    cash_balance NUMERIC(18, 2) DEFAULT 10000.00,  -- Starting capital
    total_value NUMERIC(18, 2),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- User positions
CREATE TABLE IF NOT EXISTS positions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id VARCHAR(100) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    quantity NUMERIC(18, 8) NOT NULL,
    average_price NUMERIC(18, 8) NOT NULL,
    current_price NUMERIC(18, 8),
    unrealized_pnl NUMERIC(18, 2),
    opened_at TIMESTAMPTZ DEFAULT NOW(),
    closed_at TIMESTAMPTZ,
    UNIQUE(user_id, symbol, closed_at)  -- One open position per symbol
);

CREATE INDEX IF NOT EXISTS idx_positions_user ON positions (user_id);
CREATE INDEX IF NOT EXISTS idx_positions_open ON positions (user_id, symbol) WHERE closed_at IS NULL;

-- Trade history
CREATE TABLE IF NOT EXISTS trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id VARCHAR(100) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity NUMERIC(18, 8) NOT NULL,
    price NUMERIC(18, 8) NOT NULL,
    total_cost NUMERIC(18, 2) NOT NULL,
    commission NUMERIC(18, 2) DEFAULT 0.00,
    signal_id UUID REFERENCES trading_signals(id),
    executed_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_trades_user ON trades (user_id, executed_at DESC);
CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades (symbol, executed_at DESC);

-- ============================================================================
-- BACKTESTING TABLES
-- ============================================================================

-- Backtest results
CREATE TABLE IF NOT EXISTS backtest_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id VARCHAR(100) NOT NULL,
    strategy_name VARCHAR(100) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    initial_capital NUMERIC(18, 2) NOT NULL,
    final_value NUMERIC(18, 2),
    total_return NUMERIC(8, 4),  -- Percentage
    sharpe_ratio NUMERIC(6, 4),
    max_drawdown NUMERIC(6, 4),
    win_rate NUMERIC(5, 4),
    total_trades INTEGER,
    parameters JSONB,  -- Strategy parameters
    equity_curve JSONB,  -- Daily portfolio values
    created_at TIMESTAMPTZ DEFAULT NOW(),
    status VARCHAR(20) DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'completed', 'failed'))
);

CREATE INDEX IF NOT EXISTS idx_backtest_user ON backtest_results (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_backtest_status ON backtest_results (status, created_at DESC);

-- ============================================================================
-- NEWS & SENTIMENT TABLES
-- ============================================================================

-- Market news and sentiment
CREATE TABLE IF NOT EXISTS market_news (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol VARCHAR(20),
    title TEXT NOT NULL,
    content TEXT,
    source VARCHAR(100),
    url TEXT,
    sentiment_score NUMERIC(3, 2) CHECK (sentiment_score >= -1 AND sentiment_score <= 1),
    sentiment_label VARCHAR(20),  -- POSITIVE, NEGATIVE, NEUTRAL
    published_at TIMESTAMPTZ NOT NULL,
    processed_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_news_symbol ON market_news (symbol, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_news_published ON market_news (published_at DESC);

-- ============================================================================
-- USER WATCHLISTS
-- ============================================================================

CREATE TABLE IF NOT EXISTS watchlists (
    user_id VARCHAR(100) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    added_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (user_id, symbol)
);

-- ============================================================================
-- ANALYTICS & PERFORMANCE TABLES
-- ============================================================================

-- Daily portfolio snapshots for performance tracking
CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id VARCHAR(100) NOT NULL,
    snapshot_date DATE NOT NULL,
    total_value NUMERIC(18, 2) NOT NULL,
    cash_balance NUMERIC(18, 2) NOT NULL,
    positions_value NUMERIC(18, 2) NOT NULL,
    daily_return NUMERIC(8, 4),
    cumulative_return NUMERIC(8, 4),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(user_id, snapshot_date)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_user ON portfolio_snapshots (user_id, snapshot_date DESC);

-- ============================================================================
-- UTILITY FUNCTIONS
-- ============================================================================

-- Update portfolio total value
CREATE OR REPLACE FUNCTION update_portfolio_value()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE portfolios
    SET total_value = cash_balance + (
        SELECT COALESCE(SUM(quantity * current_price), 0)
        FROM positions
        WHERE user_id = NEW.user_id AND closed_at IS NULL
    ),
    updated_at = NOW()
    WHERE user_id = NEW.user_id;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger to auto-update portfolio value on position changes
CREATE TRIGGER trigger_update_portfolio_value
AFTER INSERT OR UPDATE ON positions
FOR EACH ROW
EXECUTE FUNCTION update_portfolio_value();

-- ============================================================================
-- DATA RETENTION POLICIES (TimescaleDB)
-- ============================================================================

-- Keep 1-minute candles for 90 days, then compress
SELECT add_retention_policy('market_data', INTERVAL '90 days', if_not_exists => TRUE);

-- Compress market data older than 7 days
SELECT add_compression_policy('market_data', INTERVAL '7 days', if_not_exists => TRUE);

-- ============================================================================
-- INITIAL DATA
-- ============================================================================

-- Sample subscription plan (for testing)
-- Note: In production, this would be in the main UnifyAI database
INSERT INTO portfolios (user_id, cash_balance, total_value)
VALUES
    ('demo_user', 10000.00, 10000.00)
ON CONFLICT (user_id) DO NOTHING;

-- ============================================================================
-- VIEWS FOR ANALYTICS
-- ============================================================================

-- Active positions view
CREATE OR REPLACE VIEW active_positions AS
SELECT
    p.*,
    (p.current_price - p.average_price) * p.quantity AS unrealized_pnl_amount,
    ((p.current_price - p.average_price) / p.average_price * 100) AS unrealized_pnl_percent
FROM positions p
WHERE p.closed_at IS NULL;

-- User performance summary view
CREATE OR REPLACE VIEW user_performance AS
SELECT
    user_id,
    COUNT(*) FILTER (WHERE side = 'BUY') AS total_buys,
    COUNT(*) FILTER (WHERE side = 'SELL') AS total_sells,
    SUM(total_cost) FILTER (WHERE side = 'BUY') AS total_invested,
    SUM(total_cost) FILTER (WHERE side = 'SELL') AS total_received,
    SUM(commission) AS total_commission,
    MIN(executed_at) AS first_trade,
    MAX(executed_at) AS last_trade
FROM trades
GROUP BY user_id;

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE market_data IS 'Time-series OHLCV candle data from exchanges';
COMMENT ON TABLE trading_signals IS 'ML-generated trading signals (BUY/SELL/HOLD)';
COMMENT ON TABLE arbitrage_opportunities IS 'Cross-exchange arbitrage opportunities';
COMMENT ON TABLE portfolios IS 'User paper trading portfolios';
COMMENT ON TABLE positions IS 'Current and historical positions';
COMMENT ON TABLE trades IS 'All trade executions';
COMMENT ON TABLE backtest_results IS 'Strategy backtesting results';
COMMENT ON TABLE market_news IS 'News articles with sentiment analysis';

-- ============================================================================
-- GRANTS (for application user)
-- ============================================================================

-- Grant necessary permissions to application user
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ai_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ai_user;

-- ============================================================================
-- COMPLETE
-- ============================================================================

-- Verify TimescaleDB is working
SELECT * FROM timescaledb_information.hypertables WHERE hypertable_schema = 'public';
