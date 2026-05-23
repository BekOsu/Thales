package models

import "time"

// TradingSignal represents a buy/sell/hold signal
type TradingSignal struct {
	ID         string             `json:"id"`
	Symbol     string             `json:"symbol"`
	Signal     string             `json:"signal"` // BUY, SELL, HOLD
	Confidence float64            `json:"confidence"`
	Model      string             `json:"model"`
	Indicators map[string]float64 `json:"indicators"`
	Timestamp  time.Time          `json:"timestamp"`
}

// ArbitrageOpportunity represents a cross-exchange arbitrage opportunity
type ArbitrageOpportunity struct {
	ID              string    `json:"id"`
	Symbol          string    `json:"symbol"`
	BuyExchange     string    `json:"buy_exchange"`
	SellExchange    string    `json:"sell_exchange"`
	BuyPrice        float64   `json:"buy_price"`
	SellPrice       float64   `json:"sell_price"`
	SpreadPercent   float64   `json:"spread_percent"`
	ProfitAfterFees float64   `json:"profit_after_fees"`
	DetectedAt      time.Time `json:"detected_at"`
	ExpiresAt       time.Time `json:"expires_at"`
}

// Portfolio represents a user's paper trading portfolio
type Portfolio struct {
	UserID      string     `json:"user_id"`
	CashBalance float64    `json:"cash_balance"`
	TotalValue  float64    `json:"total_value"`
	Positions   []Position `json:"positions"`
	UpdatedAt   time.Time  `json:"updated_at"`
}

// Position represents a single asset position
type Position struct {
	Symbol        string    `json:"symbol"`
	Quantity      float64   `json:"quantity"`
	AveragePrice  float64   `json:"average_price"`
	CurrentPrice  float64   `json:"current_price"`
	UnrealizedPnL float64   `json:"unrealized_pnl"`
	OpenedAt      time.Time `json:"opened_at"`
}

// Trade represents a single trade execution
type Trade struct {
	ID         string    `json:"id"`
	UserID     string    `json:"user_id"`
	Symbol     string    `json:"symbol"`
	Side       string    `json:"side"` // BUY, SELL
	Quantity   float64   `json:"quantity"`
	Price      float64   `json:"price"`
	TotalCost  float64   `json:"total_cost"`
	Commission float64   `json:"commission"`
	SignalID   string    `json:"signal_id,omitempty"`
	ExecutedAt time.Time `json:"executed_at"`
}

// BacktestRequest represents a backtest job request
type BacktestRequest struct {
	UserID       string                 `json:"user_id"`
	StrategyName string                 `json:"strategy_name"`
	Symbol       string                 `json:"symbol"`
	StartDate    string                 `json:"start_date"`
	EndDate      string                 `json:"end_date"`
	InitialCash  float64                `json:"initial_cash"`
	Parameters   map[string]interface{} `json:"parameters"`
}

// BacktestResult represents backtest results
type BacktestResult struct {
	ID            string    `json:"id"`
	UserID        string    `json:"user_id"`
	StrategyName  string    `json:"strategy_name"`
	Symbol        string    `json:"symbol"`
	TotalReturn   float64   `json:"total_return"`
	SharpeRatio   float64   `json:"sharpe_ratio"`
	MaxDrawdown   float64   `json:"max_drawdown"`
	WinRate       float64   `json:"win_rate"`
	TotalTrades   int       `json:"total_trades"`
	FinalValue    float64   `json:"final_value"`
	EquityCurve   []float64 `json:"equity_curve"`
	CreatedAt     time.Time `json:"created_at"`
}

// MarketData represents current market data for a symbol
type MarketData struct {
	Symbol    string    `json:"symbol"`
	Price     float64   `json:"price"`
	Volume    float64   `json:"volume"`
	High24h   float64   `json:"high_24h"`
	Low24h    float64   `json:"low_24h"`
	Change24h float64   `json:"change_24h"`
	Timestamp time.Time `json:"timestamp"`
}

// OHLCV represents candlestick data
type OHLCV struct {
	Timestamp time.Time `json:"timestamp"`
	Open      float64   `json:"open"`
	High      float64   `json:"high"`
	Low       float64   `json:"low"`
	Close     float64   `json:"close"`
	Volume    float64   `json:"volume"`
}
