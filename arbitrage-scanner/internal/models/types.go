package models

import "time"

// ArbitrageOpportunity represents a detected arbitrage opportunity
type ArbitrageOpportunity struct {
	ID              string    `json:"id"`
	Type            string    `json:"type"` // "cross-exchange" or "triangular"
	Symbol          string    `json:"symbol"`
	BuyExchange     string    `json:"buy_exchange"`
	SellExchange    string    `json:"sell_exchange"`
	BuyPrice        float64   `json:"buy_price"`
	SellPrice       float64   `json:"sell_price"`
	SpreadPercent   float64   `json:"spread_percent"`
	ProfitAfterFees float64   `json:"profit_after_fees"`
	Volume          float64   `json:"volume,omitempty"`
	DetectedAt      time.Time `json:"detected_at"`
	ExpiredAt       *time.Time `json:"expired_at,omitempty"`
	Executed        bool      `json:"executed"`
}

// TriangularOpportunity represents a triangular arbitrage opportunity
type TriangularOpportunity struct {
	ID              string    `json:"id"`
	Type            string    `json:"type"` // always "triangular"
	Exchange        string    `json:"exchange"`
	Path            []string  `json:"path"` // e.g., ["BTC", "ETH", "USDT", "BTC"]
	Prices          []float64 `json:"prices"`
	SpreadPercent   float64   `json:"spread_percent"`
	ProfitAfterFees float64   `json:"profit_after_fees"`
	DetectedAt      time.Time `json:"detected_at"`
	ExpiredAt       *time.Time `json:"expired_at,omitempty"`
}

// PriceData represents price information from an exchange
type PriceData struct {
	Exchange  string    `json:"exchange"`
	Symbol    string    `json:"symbol"`
	Bid       float64   `json:"bid"`
	Ask       float64   `json:"ask"`
	MidPrice  float64   `json:"mid_price"`
	Volume    float64   `json:"volume"`
	Timestamp time.Time `json:"timestamp"`
}

// ExchangeFees represents trading fees for an exchange
type ExchangeFees struct {
	Exchange   string  `json:"exchange"`
	MakerFee   float64 `json:"maker_fee"`   // e.g., 0.001 for 0.1%
	TakerFee   float64 `json:"taker_fee"`   // e.g., 0.002 for 0.2%
	WithdrawFee float64 `json:"withdraw_fee"` // flat fee
}

// ScannerStats tracks scanner performance metrics
type ScannerStats struct {
	OpportunitiesDetected int64         `json:"opportunities_detected"`
	OpportunitiesExpired  int64         `json:"opportunities_expired"`
	AverageSpread         float64       `json:"average_spread"`
	MaxSpread             float64       `json:"max_spread"`
	ScanCycleTime         time.Duration `json:"scan_cycle_time"`
	LastScanTime          time.Time     `json:"last_scan_time"`
}

// FundingRateData holds funding rate information for a perpetual contract
type FundingRateData struct {
	Exchange             string    `json:"exchange"`
	Symbol               string    `json:"symbol"`
	FundingRate          float64   `json:"funding_rate"`
	PredictedFundingRate float64   `json:"predicted_funding_rate"`
	NextFundingTime      time.Time `json:"next_funding_time"`
	Timestamp            time.Time `json:"timestamp"`
}

// FundingRateOpportunity represents a detected funding rate arbitrage opportunity
type FundingRateOpportunity struct {
	ID                   string        `json:"id"`
	Exchange             string        `json:"exchange"`
	Symbol               string        `json:"symbol"`
	Strategy             string        `json:"strategy"`
	FundingRate          float64       `json:"funding_rate"`
	AnnualizedRate       float64       `json:"annualized_rate"`
	SpotPrice            float64       `json:"spot_price"`
	PerpPrice            float64       `json:"perp_price"`
	Basis                float64       `json:"basis"`
	EstimatedProfit      float64       `json:"estimated_profit"`
	AnnualizedProfit     float64       `json:"annualized_profit"`
	PredictedFundingRate float64       `json:"predicted_funding_rate"`
	NextFundingTime      time.Time     `json:"next_funding_time"`
	TimeToNextFunding    time.Duration `json:"time_to_next_funding"`
	DetectedAt           time.Time     `json:"detected_at"`
	Type                 string        `json:"type"`
}
