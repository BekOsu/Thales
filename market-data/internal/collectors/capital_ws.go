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
	capitalWSURL        = "wss://api-streaming-capital.backend-capital.com/connect"
	capitalPingInterval = 9 * time.Minute // Ping every 9 minutes (required every 10)
)

// CapitalCollector collects real-time data from Capital.com WebSocket API
type CapitalCollector struct {
	*BaseCollector
	apiKey    string
	cst       string
	secToken  string
	conn      *websocket.Conn
	mu        sync.RWMutex
	logger    *logrus.Logger
	startTime time.Time
}

// CapitalMessage represents incoming WebSocket message from Capital.com
type CapitalMessage struct {
	Destination   string                 `json:"destination"`
	CorrelationID int                    `json:"correlationId,omitempty"`
	Payload       map[string]interface{} `json:"payload,omitempty"`
}

// CapitalPriceUpdate represents price update payload
type CapitalPriceUpdate struct {
	Epic      string    `json:"epic"`
	Bid       float64   `json:"bid"`
	Offer     float64   `json:"offer"`
	Timestamp time.Time `json:"timestamp"`
}

// NewCapitalCollector creates a new Capital.com collector
func NewCapitalCollector(cst, secToken string, symbols []string) *CapitalCollector {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	return &CapitalCollector{
		BaseCollector: NewBaseCollector("capital.com", symbols),
		cst:           cst,
		secToken:      secToken,
		logger:        logger,
		startTime:     time.Now(),
	}
}

// Start begins collecting data from Capital.com WebSocket
func (c *CapitalCollector) Start(ctx context.Context) error {
	c.logger.WithFields(logrus.Fields{
		"collector": c.name,
		"symbols":   c.symbols,
	}).Info("Starting Capital.com WebSocket collector")

	c.stats.Status = "connecting"

	// Connect to WebSocket
	if err := c.connect(); err != nil {
		c.stats.Status = "error"
		c.stats.Error = err.Error()
		return fmt.Errorf("failed to connect to Capital.com WebSocket: %w", err)
	}

	// Subscribe to symbols
	if err := c.subscribeToSymbols(); err != nil {
		c.stats.Status = "error"
		c.stats.Error = err.Error()
		return fmt.Errorf("failed to subscribe to symbols: %w", err)
	}

	c.stats.Status = "running"

	// Start message reader
	go c.readMessages(ctx)

	// Start ping routine
	go c.pingRoutine(ctx)

	c.logger.Info("Capital.com collector started successfully")
	return nil
}

// connect establishes WebSocket connection
func (c *CapitalCollector) connect() error {
	c.mu.Lock()
	defer c.mu.Unlock()

	dialer := websocket.DefaultDialer
	dialer.HandshakeTimeout = 10 * time.Second

	conn, _, err := dialer.Dial(capitalWSURL, nil)
	if err != nil {
		return fmt.Errorf("websocket dial failed: %w", err)
	}

	c.conn = conn
	c.logger.Info("WebSocket connection established")

	return nil
}

// subscribeToSymbols subscribes to market data for configured symbols
func (c *CapitalCollector) subscribeToSymbols() error {
	c.mu.RLock()
	defer c.mu.RUnlock()

	if c.conn == nil {
		return fmt.Errorf("websocket connection not established")
	}

	// Subscribe message format for Capital.com
	subscribeMsg := map[string]interface{}{
		"destination":   "marketData.subscribe",
		"correlationId": 1,
		"cst":           c.cst,
		"securityToken": c.secToken,
		"payload": map[string]interface{}{
			"epics": c.symbols,
		},
	}

	if err := c.conn.WriteJSON(subscribeMsg); err != nil {
		return fmt.Errorf("failed to send subscribe message: %w", err)
	}

	c.logger.WithField("symbols", c.symbols).Info("Subscribed to symbols")
	return nil
}

// readMessages reads incoming WebSocket messages
func (c *CapitalCollector) readMessages(ctx context.Context) {
	defer func() {
		if c.conn != nil {
			c.conn.Close()
		}
	}()

	for {
		select {
		case <-ctx.Done():
			c.logger.Info("Context cancelled, stopping message reader")
			return
		case <-c.stopChan:
			c.logger.Info("Stop signal received, stopping message reader")
			return
		default:
			var msg CapitalMessage
			if err := c.conn.ReadJSON(&msg); err != nil {
				c.stats.MessagesErr++
				c.logger.WithError(err).Error("Failed to read message")

				// Attempt reconnection
				c.logger.Info("Attempting to reconnect...")
				time.Sleep(time.Duration(c.reconnectTime) * time.Second)
				if err := c.connect(); err != nil {
					c.logger.WithError(err).Error("Reconnection failed")
					continue
				}
				if err := c.subscribeToSymbols(); err != nil {
					c.logger.WithError(err).Error("Re-subscription failed")
				}
				continue
			}

			c.stats.MessagesRecv++
			c.stats.LastMessageTime = time.Now()

			// Process message
			c.processMessage(&msg)
		}
	}
}

// processMessage processes incoming market data message
func (c *CapitalCollector) processMessage(msg *CapitalMessage) {
	if msg.Destination != "price.update" {
		// Ignore non-price messages (confirmations, heartbeats, etc.)
		return
	}

	// Parse price update
	payload := msg.Payload
	epic, ok := payload["epic"].(string)
	if !ok {
		c.logger.Warn("Missing epic in price update")
		return
	}

	bid, _ := payload["bid"].(float64)
	offer, _ := payload["offer"].(float64)

	// Calculate mid price
	midPrice := (bid + offer) / 2

	tick := &models.TickData{
		Symbol:    epic,
		Exchange:  "capital.com",
		Price:     midPrice,
		Bid:       bid,
		Ask:       offer,
		Timestamp: time.Now(),
	}

	// Send to channel (non-blocking)
	select {
	case c.dataChan <- tick:
		c.logger.WithFields(logrus.Fields{
			"symbol": epic,
			"bid":    bid,
			"ask":    offer,
			"price":  midPrice,
		}).Debug("Price update processed")
	default:
		c.logger.Warn("Data channel full, dropping tick")
	}
}

// pingRoutine sends periodic ping messages to keep connection alive
func (c *CapitalCollector) pingRoutine(ctx context.Context) {
	ticker := time.NewTicker(capitalPingInterval)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			return
		case <-c.stopChan:
			return
		case <-ticker.C:
			c.mu.RLock()
			if c.conn != nil {
				// Send ping message
				pingMsg := map[string]interface{}{
					"destination": "ping",
				}
				if err := c.conn.WriteJSON(pingMsg); err != nil {
					c.logger.WithError(err).Error("Failed to send ping")
				} else {
					c.logger.Debug("Ping sent")
				}
			}
			c.mu.RUnlock()
		}
	}
}

// Subscribe adds symbols to watch list
func (c *CapitalCollector) Subscribe(symbols []string) error {
	c.mu.Lock()
	c.symbols = append(c.symbols, symbols...)
	c.mu.Unlock()

	// Re-subscribe with updated list
	return c.subscribeToSymbols()
}

// Unsubscribe removes symbols from watch list
func (c *CapitalCollector) Unsubscribe(symbols []string) error {
	c.mu.Lock()
	defer c.mu.Unlock()

	// Remove symbols from list
	symbolMap := make(map[string]bool)
	for _, s := range symbols {
		symbolMap[s] = true
	}

	newSymbols := []string{}
	for _, s := range c.symbols {
		if !symbolMap[s] {
			newSymbols = append(newSymbols, s)
		}
	}
	c.symbols = newSymbols

	return c.subscribeToSymbols()
}

// Stop gracefully stops the collector
func (c *CapitalCollector) Stop() error {
	c.logger.Info("Stopping Capital.com collector")
	c.stats.Status = "stopped"

	close(c.stopChan)

	c.mu.Lock()
	if c.conn != nil {
		c.conn.Close()
	}
	c.mu.Unlock()

	c.logger.Info("Capital.com collector stopped")
	return nil
}

// GetStats returns current collector statistics
func (c *CapitalCollector) GetStats() models.CollectorStats {
	c.stats.Uptime = time.Since(c.startTime)
	return c.stats
}
