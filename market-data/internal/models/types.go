package models

import "time"

// MarketDataPoint represents a single OHLCV candle
type MarketDataPoint struct {
	Time     time.Time `json:"time"`
	Symbol   string    `json:"symbol"`
	Exchange string    `json:"exchange"`
	Open     float64   `json:"open"`
	High     float64   `json:"high"`
	Low      float64   `json:"low"`
	Close    float64   `json:"close"`
	Volume   float64   `json:"volume"`
}

// TickData represents real-time price tick
type TickData struct {
	Symbol    string    `json:"symbol"`
	Exchange  string    `json:"exchange"`
	Price     float64   `json:"price"`
	Bid       float64   `json:"bid"`
	Ask       float64   `json:"ask"`
	Volume    float64   `json:"volume"`
	Timestamp time.Time `json:"timestamp"`
}

// CollectorStats tracks collector health and performance
type CollectorStats struct {
	CollectorName   string        `json:"collector_name"`
	Status          string        `json:"status"` // running, stopped, error
	MessagesRecv    int64         `json:"messages_received"`
	MessagesErr     int64         `json:"messages_error"`
	LastMessageTime time.Time     `json:"last_message_time"`
	AvgLatency      time.Duration `json:"avg_latency"`
	Uptime          time.Duration `json:"uptime"`
	Error           string        `json:"error,omitempty"`
}

// CollectorConfig holds configuration for data collectors
type CollectorConfig struct {
	Enabled       bool              `json:"enabled"`
	Name          string            `json:"name"`
	Symbols       []string          `json:"symbols"`
	ReconnectTime time.Duration     `json:"reconnect_time"`
	Credentials   map[string]string `json:"credentials,omitempty"`
}
