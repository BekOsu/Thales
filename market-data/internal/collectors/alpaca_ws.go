package collectors

import (
	"context"
	"fmt"
	"sync"
	"time"

	"github.com/gorilla/websocket"
	"github.com/sirupsen/logrus"
	"thales/market-data/internal/models"
)

const (
	alpacaWSURL = "wss://stream.data.alpaca.markets/v2/iex" // Free tier: IEX data
	// alpacaWSURL = "wss://stream.data.alpaca.markets/v2/sip" // Paid: SIP data
)

// AlpacaCollector collects real-time stock data from Alpaca WebSocket API
type AlpacaCollector struct {
	*BaseCollector
	apiKey    string
	apiSecret string
	conn      *websocket.Conn
	mu        sync.RWMutex
	logger    *logrus.Logger
	startTime time.Time
}

// AlpacaAuthMessage represents authentication message
type AlpacaAuthMessage struct {
	Action string `json:"action"`
	Key    string `json:"key"`
	Secret string `json:"secret"`
}

// AlpacaSubscribeMessage represents subscribe message
type AlpacaSubscribeMessage struct {
	Action string   `json:"action"`
	Trades []string `json:"trades,omitempty"`
	Quotes []string `json:"quotes,omitempty"`
	Bars   []string `json:"bars,omitempty"`
}

// AlpacaTradeMessage represents trade data
type AlpacaTradeMessage struct {
	Type      string  `json:"T"` // "t" for trade
	Symbol    string  `json:"S"` // Symbol
	ID        int64   `json:"i"` // Trade ID
	Exchange  string  `json:"x"` // Exchange
	Price     float64 `json:"p"` // Price
	Size      int     `json:"s"` // Size
	Timestamp int64   `json:"t"` // Timestamp (nanoseconds)
	Conditions []string `json:"c"` // Conditions
	Tape      string  `json:"z"` // Tape
}

// AlpacaQuoteMessage represents quote data
type AlpacaQuoteMessage struct {
	Type       string  `json:"T"` // "q" for quote
	Symbol     string  `json:"S"` // Symbol
	BidExchange string  `json:"bx"` // Bid exchange
	BidPrice   float64 `json:"bp"` // Bid price
	BidSize    int     `json:"bs"` // Bid size
	AskExchange string  `json:"ax"` // Ask exchange
	AskPrice   float64 `json:"ap"` // Ask price
	AskSize    int     `json:"as"` // Ask size
	Timestamp  int64   `json:"t"`  // Timestamp (nanoseconds)
	Conditions []string `json:"c"` // Conditions
	Tape      string  `json:"z"` // Tape
}

// NewAlpacaCollector creates a new Alpaca WebSocket collector
func NewAlpacaCollector(apiKey, apiSecret string, symbols []string) *AlpacaCollector {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	return &AlpacaCollector{
		BaseCollector: NewBaseCollector("alpaca", symbols),
		apiKey:        apiKey,
		apiSecret:     apiSecret,
		logger:        logger,
		startTime:     time.Now(),
	}
}

// Start begins collecting data from Alpaca WebSocket
func (a *AlpacaCollector) Start(ctx context.Context) error {
	a.logger.WithFields(logrus.Fields{
		"collector": a.name,
		"symbols":   a.symbols,
	}).Info("Starting Alpaca WebSocket collector")

	a.stats.Status = "connecting"

	// Connect to WebSocket
	if err := a.connect(); err != nil {
		a.stats.Status = "error"
		a.stats.Error = err.Error()
		return fmt.Errorf("failed to connect to Alpaca WebSocket: %w", err)
	}

	// Authenticate
	if err := a.authenticate(); err != nil {
		a.stats.Status = "error"
		a.stats.Error = err.Error()
		return fmt.Errorf("failed to authenticate: %w", err)
	}

	// Subscribe to symbols
	if err := a.subscribeToSymbols(); err != nil {
		a.stats.Status = "error"
		a.stats.Error = err.Error()
		return fmt.Errorf("failed to subscribe to symbols: %w", err)
	}

	a.stats.Status = "running"

	// Start message reader
	go a.readMessages(ctx)

	a.logger.Info("Alpaca collector started successfully")
	return nil
}

// connect establishes WebSocket connection
func (a *AlpacaCollector) connect() error {
	a.mu.Lock()
	defer a.mu.Unlock()

	dialer := websocket.DefaultDialer
	dialer.HandshakeTimeout = 10 * time.Second

	conn, _, err := dialer.Dial(alpacaWSURL, nil)
	if err != nil {
		return fmt.Errorf("websocket dial failed: %w", err)
	}

	a.conn = conn
	a.logger.Info("WebSocket connection established")

	return nil
}

// authenticate sends authentication message
func (a *AlpacaCollector) authenticate() error {
	a.mu.RLock()
	defer a.mu.RUnlock()

	if a.conn == nil {
		return fmt.Errorf("websocket connection not established")
	}

	authMsg := AlpacaAuthMessage{
		Action: "auth",
		Key:    a.apiKey,
		Secret: a.apiSecret,
	}

	if err := a.conn.WriteJSON(authMsg); err != nil {
		return fmt.Errorf("failed to send auth message: %w", err)
	}

	// Wait for auth response
	var response []map[string]interface{}
	if err := a.conn.ReadJSON(&response); err != nil {
		return fmt.Errorf("failed to read auth response: %w", err)
	}

	// Check if authenticated
	if len(response) > 0 {
		if msgType, ok := response[0]["T"].(string); ok && msgType == "success" {
			if msg, ok := response[0]["msg"].(string); ok && msg == "authenticated" {
				a.logger.Info("Authenticated successfully")
				return nil
			}
		}
		if msgType, ok := response[0]["T"].(string); ok && msgType == "error" {
			if msg, ok := response[0]["msg"].(string); ok {
				return fmt.Errorf("authentication failed: %s", msg)
			}
		}
	}

	return fmt.Errorf("unexpected auth response: %v", response)
}

// subscribeToSymbols subscribes to trades and quotes for configured symbols
func (a *AlpacaCollector) subscribeToSymbols() error {
	a.mu.RLock()
	defer a.mu.RUnlock()

	if a.conn == nil {
		return fmt.Errorf("websocket connection not established")
	}

	subMsg := AlpacaSubscribeMessage{
		Action: "subscribe",
		Trades: a.symbols,
		Quotes: a.symbols,
	}

	if err := a.conn.WriteJSON(subMsg); err != nil {
		return fmt.Errorf("failed to send subscribe message: %w", err)
	}

	a.logger.WithField("symbols", a.symbols).Info("Subscribed to symbols")
	return nil
}

// readMessages reads incoming WebSocket messages
func (a *AlpacaCollector) readMessages(ctx context.Context) {
	defer func() {
		if a.conn != nil {
			a.conn.Close()
		}
	}()

	for {
		select {
		case <-ctx.Done():
			a.logger.Info("Context cancelled, stopping message reader")
			return
		case <-a.stopChan:
			a.logger.Info("Stop signal received, stopping message reader")
			return
		default:
			var messages []map[string]interface{}
			if err := a.conn.ReadJSON(&messages); err != nil {
				a.stats.MessagesErr++
				a.logger.WithError(err).Error("Failed to read message")

				// Attempt reconnection
				a.logger.Info("Attempting to reconnect...")
				time.Sleep(time.Duration(a.reconnectTime) * time.Second)
				if err := a.connect(); err != nil {
					a.logger.WithError(err).Error("Reconnection failed")
					continue
				}
				if err := a.authenticate(); err != nil {
					a.logger.WithError(err).Error("Re-authentication failed")
					continue
				}
				if err := a.subscribeToSymbols(); err != nil {
					a.logger.WithError(err).Error("Re-subscription failed")
				}
				continue
			}

			a.stats.MessagesRecv++
			a.stats.LastMessageTime = time.Now()

			// Process each message in batch
			for _, msg := range messages {
				a.processMessage(msg)
			}
		}
	}
}

// processMessage processes incoming market data message
func (a *AlpacaCollector) processMessage(msg map[string]interface{}) {
	msgType, ok := msg["T"].(string)
	if !ok {
		return
	}

	switch msgType {
	case "t": // Trade
		a.processTradeMessage(msg)
	case "q": // Quote
		a.processQuoteMessage(msg)
	case "subscription":
		a.logger.WithField("msg", msg).Info("Subscription confirmation")
	case "error":
		a.logger.WithField("msg", msg).Error("Error message received")
	}
}

// processTradeMessage processes trade message
func (a *AlpacaCollector) processTradeMessage(msg map[string]interface{}) {
	symbol, _ := msg["S"].(string)
	price, _ := msg["p"].(float64)
	size, _ := msg["s"].(float64)
	timestamp, _ := msg["t"].(float64)

	if symbol == "" || price == 0 {
		return
	}

	tick := &models.TickData{
		Symbol:    symbol,
		Exchange:  "alpaca",
		Price:     price,
		Volume:    size,
		Timestamp: time.Unix(0, int64(timestamp)),
	}

	// Send to channel (non-blocking)
	select {
	case a.dataChan <- tick:
		a.logger.WithFields(logrus.Fields{
			"symbol": symbol,
			"price":  price,
			"size":   size,
		}).Debug("Trade processed")
	default:
		a.logger.Warn("Data channel full, dropping tick")
	}
}

// processQuoteMessage processes quote message (bid/ask)
func (a *AlpacaCollector) processQuoteMessage(msg map[string]interface{}) {
	symbol, _ := msg["S"].(string)
	bidPrice, _ := msg["bp"].(float64)
	askPrice, _ := msg["ap"].(float64)
	timestamp, _ := msg["t"].(float64)

	if symbol == "" || bidPrice == 0 || askPrice == 0 {
		return
	}

	// Use mid price
	midPrice := (bidPrice + askPrice) / 2

	tick := &models.TickData{
		Symbol:    symbol,
		Exchange:  "alpaca",
		Price:     midPrice,
		Bid:       bidPrice,
		Ask:       askPrice,
		Timestamp: time.Unix(0, int64(timestamp)),
	}

	// Send to channel (non-blocking)
	select {
	case a.dataChan <- tick:
		a.logger.WithFields(logrus.Fields{
			"symbol": symbol,
			"bid":    bidPrice,
			"ask":    askPrice,
			"mid":    midPrice,
		}).Debug("Quote processed")
	default:
		// Channel full, skip
	}
}

// Subscribe adds symbols to watch list
func (a *AlpacaCollector) Subscribe(symbols []string) error {
	a.mu.Lock()
	a.symbols = append(a.symbols, symbols...)
	a.mu.Unlock()

	// Subscribe to new symbols
	subMsg := AlpacaSubscribeMessage{
		Action: "subscribe",
		Trades: symbols,
		Quotes: symbols,
	}

	a.mu.RLock()
	defer a.mu.RUnlock()

	if a.conn != nil {
		if err := a.conn.WriteJSON(subMsg); err != nil {
			return fmt.Errorf("failed to subscribe: %w", err)
		}
	}

	a.logger.WithField("symbols", symbols).Info("Subscribed to new symbols")
	return nil
}

// Unsubscribe removes symbols from watch list
func (a *AlpacaCollector) Unsubscribe(symbols []string) error {
	a.mu.Lock()
	defer a.mu.Unlock()

	// Remove symbols from list
	symbolMap := make(map[string]bool)
	for _, s := range symbols {
		symbolMap[s] = true
	}

	newSymbols := []string{}
	for _, s := range a.symbols {
		if !symbolMap[s] {
			newSymbols = append(newSymbols, s)
		}
	}
	a.symbols = newSymbols

	// Unsubscribe from WebSocket
	unsubMsg := AlpacaSubscribeMessage{
		Action: "unsubscribe",
		Trades: symbols,
		Quotes: symbols,
	}

	if a.conn != nil {
		if err := a.conn.WriteJSON(unsubMsg); err != nil {
			return fmt.Errorf("failed to unsubscribe: %w", err)
		}
	}

	a.logger.WithField("symbols", symbols).Info("Unsubscribed from symbols")
	return nil
}

// Stop gracefully stops the collector
func (a *AlpacaCollector) Stop() error {
	a.logger.Info("Stopping Alpaca collector")
	a.stats.Status = "stopped"

	close(a.stopChan)

	a.mu.Lock()
	if a.conn != nil {
		a.conn.Close()
	}
	a.mu.Unlock()

	a.logger.Info("Alpaca collector stopped")
	return nil
}

// GetStats returns current collector statistics
func (a *AlpacaCollector) GetStats() models.CollectorStats {
	a.stats.Uptime = time.Since(a.startTime)
	return a.stats
}
