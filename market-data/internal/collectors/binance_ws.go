package collectors

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"sync"
	"time"

	"github.com/gorilla/websocket"
	"github.com/sirupsen/logrus"
	"thales/market-data/internal/models"
)

const (
	binanceWSURL        = "wss://stream.binance.com:9443/ws"
	binancePingInterval = 3 * time.Minute // Binance disconnects after 10 min of no messages
)

// BinanceCollector collects real-time crypto data from Binance WebSocket
type BinanceCollector struct {
	*BaseCollector
	conn      *websocket.Conn
	mu        sync.RWMutex
	logger    *logrus.Logger
	startTime time.Time
}

// BinanceTradeMessage represents trade stream message from Binance
type BinanceTradeMessage struct {
	EventType string `json:"e"` // "trade"
	EventTime int64  `json:"E"` // Event time
	Symbol    string `json:"s"` // Symbol
	TradeID   int64  `json:"t"` // Trade ID
	Price     string `json:"p"` // Price
	Quantity  string `json:"q"` // Quantity
	TradeTime int64  `json:"T"` // Trade time
}

// flexStr accepts both JSON strings ("77306.79") and raw numbers (77306.79).
// Binance changed their ticker stream to send prices as numbers in combined streams.
type flexStr string

func (f *flexStr) UnmarshalJSON(b []byte) error {
	if len(b) == 0 || string(b) == "null" {
		*f = ""
		return nil
	}
	if b[0] == '"' {
		var s string
		if err := json.Unmarshal(b, &s); err != nil {
			return err
		}
		*f = flexStr(s)
		return nil
	}
	*f = flexStr(b)
	return nil
}

// BinanceTickerMessage represents 24hr ticker message
type BinanceTickerMessage struct {
	EventType        string  `json:"e"` // "24hrTicker"
	EventTime        int64   `json:"E"`
	Symbol           string  `json:"s"`
	PriceChange      flexStr `json:"p"`
	ChangePercent    flexStr `json:"P"`
	WeightedAvgPrice flexStr `json:"w"`
	LastPrice        flexStr `json:"c"`
	LastQuantity     flexStr `json:"Q"`
	BidPrice         flexStr `json:"b"`
	BidQuantity      flexStr `json:"B"`
	AskPrice         flexStr `json:"a"`
	AskQuantity      flexStr `json:"A"`
	Open             flexStr `json:"o"`
	High             flexStr `json:"h"`
	Low              flexStr `json:"l"`
	Volume           flexStr `json:"v"`
	QuoteVolume      flexStr `json:"q"`
	// Explicit tags for uppercase Binance fields prevent Go's case-insensitive
	// JSON decoder from clobbering lowercase fields (e.g. "C" → "c" = LastPrice).
	OpenTime    int64 `json:"O"` // stats window open time — keeps "O" away from Open
	CloseTime   int64 `json:"C"` // stats window close time — keeps "C" away from LastPrice
	FirstTrade  int64 `json:"F"` // first trade ID
	LastTrade   int64 `json:"L"` // last trade ID — keeps "L" away from Low
	NumTrades   int64 `json:"n"` // total number of trades
}

// NewBinanceCollector creates a new Binance WebSocket collector
func NewBinanceCollector(symbols []string) *BinanceCollector {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	return &BinanceCollector{
		BaseCollector: NewBaseCollector("binance", symbols),
		logger:        logger,
		startTime:     time.Now(),
	}
}

// Start begins collecting data from Binance WebSocket
func (b *BinanceCollector) Start(ctx context.Context) error {
	b.logger.WithFields(logrus.Fields{
		"collector": b.name,
		"symbols":   b.symbols,
	}).Info("Starting Binance WebSocket collector")

	b.stats.Status = "connecting"

	// Connect to WebSocket with streams
	if err := b.connect(); err != nil {
		b.stats.Status = "error"
		b.stats.Error = err.Error()
		return fmt.Errorf("failed to connect to Binance WebSocket: %w", err)
	}

	b.stats.Status = "running"

	// Start message reader
	go b.readMessages(ctx)

	// Start ping routine
	go b.pingRoutine(ctx)

	b.logger.Info("Binance collector started successfully")
	return nil
}

// connect establishes WebSocket connection with subscribed streams
func (b *BinanceCollector) connect() error {
	b.mu.Lock()
	defer b.mu.Unlock()

	// Build stream names
	streams := b.buildStreamNames()
	streamParam := strings.Join(streams, "/")

	// Construct WebSocket URL with streams
	wsURL := fmt.Sprintf("%s/%s", binanceWSURL, streamParam)

	dialer := websocket.DefaultDialer
	dialer.HandshakeTimeout = 10 * time.Second

	conn, _, err := dialer.Dial(wsURL, nil)
	if err != nil {
		return fmt.Errorf("websocket dial failed: %w", err)
	}

	b.conn = conn
	b.logger.WithField("streams", streams).Info("WebSocket connection established")

	return nil
}

// buildStreamNames converts symbols to Binance stream names
func (b *BinanceCollector) buildStreamNames() []string {
	streams := []string{}
	for _, symbol := range b.symbols {
		// Convert BTC-USDT to btcusdt@trade
		normalizedSymbol := strings.ToLower(strings.ReplaceAll(symbol, "-", ""))
		streams = append(streams, fmt.Sprintf("%s@trade", normalizedSymbol))
		// Also subscribe to ticker for bid/ask
		streams = append(streams, fmt.Sprintf("%s@ticker", normalizedSymbol))
	}
	return streams
}

// readMessages reads incoming WebSocket messages
func (b *BinanceCollector) readMessages(ctx context.Context) {
	defer func() {
		if b.conn != nil {
			b.conn.Close()
		}
	}()

	for {
		select {
		case <-ctx.Done():
			b.logger.Info("Context cancelled, stopping message reader")
			return
		case <-b.stopChan:
			b.logger.Info("Stop signal received, stopping message reader")
			return
		default:
			_, message, err := b.conn.ReadMessage()
			if err != nil {
				b.stats.MessagesErr++
				b.logger.WithError(err).Error("Failed to read message")

				// Attempt reconnection
				b.logger.Info("Attempting to reconnect...")
				time.Sleep(time.Duration(b.reconnectTime) * time.Second)
				if err := b.connect(); err != nil {
					b.logger.WithError(err).Error("Reconnection failed")
					continue
				}
				continue
			}

			b.stats.MessagesRecv++
			b.stats.LastMessageTime = time.Now()

			// Process message
			b.processMessage(message)
		}
	}
}

// processMessage processes incoming market data message
func (b *BinanceCollector) processMessage(message []byte) {
	// Try to determine message type
	var baseMsg map[string]interface{}
	if err := json.Unmarshal(message, &baseMsg); err != nil {
		b.logger.WithError(err).Error("Failed to unmarshal base message")
		return
	}

	eventType, ok := baseMsg["e"].(string)
	if !ok {
		return
	}

	switch eventType {
	case "trade":
		b.processTradeMessage(message)
	case "24hrTicker":
		b.processTickerMessage(message)
	}
}

// processTradeMessage processes trade stream message
func (b *BinanceCollector) processTradeMessage(message []byte) {
	var trade BinanceTradeMessage
	if err := json.Unmarshal(message, &trade); err != nil {
		b.logger.WithError(err).Error("Failed to unmarshal trade message")
		return
	}

	price := parseFloat(trade.Price)
	quantity := parseFloat(trade.Quantity)

	tick := &models.TickData{
		Symbol:    trade.Symbol,
		Exchange:  "binance",
		Price:     price,
		Volume:    quantity,
		Timestamp: time.UnixMilli(trade.TradeTime),
	}

	// Send to channel (non-blocking)
	select {
	case b.dataChan <- tick:
		b.logger.WithFields(logrus.Fields{
			"symbol": trade.Symbol,
			"price":  price,
			"volume": quantity,
		}).Debug("Trade processed")
	default:
		b.logger.Warn("Data channel full, dropping tick")
	}
}

// processTickerMessage processes 24hr ticker message (for bid/ask)
func (b *BinanceCollector) processTickerMessage(message []byte) {
	var ticker BinanceTickerMessage
	if err := json.Unmarshal(message, &ticker); err != nil {
		b.logger.WithError(err).Error("Failed to unmarshal ticker message")
		return
	}

	price := parseFloat(string(ticker.LastPrice))
	bid := parseFloat(string(ticker.BidPrice))
	ask := parseFloat(string(ticker.AskPrice))
	volume := parseFloat(string(ticker.Volume))

	tick := &models.TickData{
		Symbol:    ticker.Symbol,
		Exchange:  "binance",
		Price:     price,
		Bid:       bid,
		Ask:       ask,
		Volume:    volume,
		Timestamp: time.UnixMilli(ticker.EventTime),
	}

	// Send to channel (non-blocking)
	select {
	case b.dataChan <- tick:
		b.logger.WithFields(logrus.Fields{
			"symbol": ticker.Symbol,
			"price":  price,
			"bid":    bid,
			"ask":    ask,
		}).Debug("Ticker processed")
	default:
		// Channel full, skip
	}
}

// pingRoutine sends periodic pong messages to keep connection alive
func (b *BinanceCollector) pingRoutine(ctx context.Context) {
	ticker := time.NewTicker(binancePingInterval)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			return
		case <-b.stopChan:
			return
		case <-ticker.C:
			b.mu.RLock()
			if b.conn != nil {
				// Binance uses pong messages
				if err := b.conn.WriteMessage(websocket.PongMessage, []byte{}); err != nil {
					b.logger.WithError(err).Error("Failed to send pong")
				} else {
					b.logger.Debug("Pong sent")
				}
			}
			b.mu.RUnlock()
		}
	}
}

// Subscribe adds symbols to watch list
func (b *BinanceCollector) Subscribe(symbols []string) error {
	b.mu.Lock()
	b.symbols = append(b.symbols, symbols...)
	b.mu.Unlock()

	// Reconnect with new symbols
	b.logger.Info("Reconnecting with updated symbol list")
	if err := b.connect(); err != nil {
		return err
	}

	return nil
}

// Unsubscribe removes symbols from watch list
func (b *BinanceCollector) Unsubscribe(symbols []string) error {
	b.mu.Lock()
	defer b.mu.Unlock()

	// Remove symbols from list
	symbolMap := make(map[string]bool)
	for _, s := range symbols {
		symbolMap[s] = true
	}

	newSymbols := []string{}
	for _, s := range b.symbols {
		if !symbolMap[s] {
			newSymbols = append(newSymbols, s)
		}
	}
	b.symbols = newSymbols

	// Reconnect with updated list
	return b.connect()
}

// Stop gracefully stops the collector
func (b *BinanceCollector) Stop() error {
	b.logger.Info("Stopping Binance collector")
	b.stats.Status = "stopped"

	close(b.stopChan)

	b.mu.Lock()
	if b.conn != nil {
		b.conn.Close()
	}
	b.mu.Unlock()

	b.logger.Info("Binance collector stopped")
	return nil
}

// GetStats returns current collector statistics
func (b *BinanceCollector) GetStats() models.CollectorStats {
	b.stats.Uptime = time.Since(b.startTime)
	return b.stats
}
