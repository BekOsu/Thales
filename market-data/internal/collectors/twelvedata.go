package collectors

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/sirupsen/logrus"
	"golang.org/x/time/rate"
	"thales/market-data/internal/models"
)

const (
	twelveDataBaseURL     = "https://api.twelvedata.com"
	twelveDataPollInterval = 60 * time.Second // Poll every 60 seconds
)

// TwelveDataCollector collects data from Twelve Data REST API
type TwelveDataCollector struct {
	*BaseCollector
	apiKey      string
	httpClient  *http.Client
	rateLimiter *rate.Limiter
	mu          sync.RWMutex
	logger      *logrus.Logger
	startTime   time.Time
}

// TwelveDataQuoteResponse represents the API response for quote
type TwelveDataQuoteResponse struct {
	Symbol    string  `json:"symbol"`
	Name      string  `json:"name"`
	Exchange  string  `json:"exchange"`
	Currency  string  `json:"currency"`
	Datetime  string  `json:"datetime"`
	Timestamp int64   `json:"timestamp"`
	Open      string  `json:"open"`
	High      string  `json:"high"`
	Low       string  `json:"low"`
	Close     string  `json:"close"`
	Volume    string  `json:"volume"`
	IsMarketOpen bool `json:"is_market_open"`
}

// TwelveDataBatchResponse represents batch quote response
type TwelveDataBatchResponse map[string]TwelveDataQuoteResponse

// NewTwelveDataCollector creates a new Twelve Data collector
func NewTwelveDataCollector(apiKey string, symbols []string) *TwelveDataCollector {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	// Rate limiter: 800 calls/day = ~0.55 calls/min = 1 call per 110 seconds
	// To be safe, use 120 seconds between calls
	return &TwelveDataCollector{
		BaseCollector: NewBaseCollector("twelvedata", symbols),
		apiKey:        apiKey,
		httpClient: &http.Client{
			Timeout: 10 * time.Second,
		},
		rateLimiter: rate.NewLimiter(rate.Every(120*time.Second), 1),
		logger:      logger,
		startTime:   time.Now(),
	}
}

// Start begins collecting data from Twelve Data API
func (t *TwelveDataCollector) Start(ctx context.Context) error {
	t.logger.WithFields(logrus.Fields{
		"collector": t.name,
		"symbols":   t.symbols,
	}).Info("Starting Twelve Data collector")

	t.stats.Status = "running"

	// Start polling routine
	go t.pollData(ctx)

	t.logger.Info("Twelve Data collector started successfully")
	return nil
}

// pollData continuously polls Twelve Data API
func (t *TwelveDataCollector) pollData(ctx context.Context) {
	ticker := time.NewTicker(twelveDataPollInterval)
	defer ticker.Stop()

	// Initial fetch
	t.fetchBatch(ctx)

	for {
		select {
		case <-ctx.Done():
			t.logger.Info("Context cancelled, stopping Twelve Data poller")
			return
		case <-t.stopChan:
			t.logger.Info("Stop signal received, stopping Twelve Data poller")
			return
		case <-ticker.C:
			t.fetchBatch(ctx)
		}
	}
}

// fetchBatch fetches quotes for all symbols in a single batch request
func (t *TwelveDataCollector) fetchBatch(ctx context.Context) {
	t.mu.RLock()
	symbols := make([]string, len(t.symbols))
	copy(symbols, t.symbols)
	t.mu.RUnlock()

	if len(symbols) == 0 {
		return
	}

	// Rate limit
	if err := t.rateLimiter.Wait(ctx); err != nil {
		t.logger.WithError(err).Error("Rate limiter error")
		return
	}

	// Twelve Data supports batch quotes (comma-separated symbols)
	symbolList := strings.Join(symbols, ",")

	// Build URL
	url := fmt.Sprintf("%s/quote?symbol=%s&apikey=%s",
		twelveDataBaseURL, symbolList, t.apiKey)

	// Make request
	resp, err := t.httpClient.Get(url)
	if err != nil {
		t.stats.MessagesErr++
		t.logger.WithError(err).Error("HTTP request failed")
		return
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		t.stats.MessagesErr++
		body, _ := io.ReadAll(resp.Body)
		t.logger.WithFields(logrus.Fields{
			"status": resp.StatusCode,
			"body":   string(body),
		}).Error("API returned non-200 status")
		return
	}

	// Parse response
	body, err := io.ReadAll(resp.Body)
	if err != nil {
		t.stats.MessagesErr++
		t.logger.WithError(err).Error("Failed to read response body")
		return
	}

	// Try single quote first
	if len(symbols) == 1 {
		var singleQuote TwelveDataQuoteResponse
		if err := json.Unmarshal(body, &singleQuote); err == nil {
			t.processQuote(singleQuote)
			t.stats.MessagesRecv++
			t.stats.LastMessageTime = time.Now()
			return
		}
	}

	// Try batch response
	var batchResp TwelveDataBatchResponse
	if err := json.Unmarshal(body, &batchResp); err != nil {
		t.stats.MessagesErr++
		t.logger.WithError(err).WithField("body", string(body)).Error("Failed to decode response")
		return
	}

	// Process each quote
	for _, quote := range batchResp {
		t.processQuote(quote)
	}

	t.stats.MessagesRecv++
	t.stats.LastMessageTime = time.Now()

	t.logger.WithField("count", len(batchResp)).Info("Batch quotes fetched")
}

// processQuote processes a single quote
func (t *TwelveDataCollector) processQuote(quote TwelveDataQuoteResponse) {
	if quote.Symbol == "" {
		return
	}

	// Parse values
	close := parseFloat(quote.Close)
	volume := parseFloat(quote.Volume)

	if close == 0 {
		return
	}

	// Create tick data
	tick := &models.TickData{
		Symbol:    quote.Symbol,
		Exchange:  "twelvedata",
		Price:     close,
		Volume:    volume,
		Timestamp: time.Unix(quote.Timestamp, 0),
	}

	// Send to channel (non-blocking)
	select {
	case t.dataChan <- tick:
		t.logger.WithFields(logrus.Fields{
			"symbol": quote.Symbol,
			"price":  close,
			"volume": volume,
			"market_open": quote.IsMarketOpen,
		}).Debug("Quote fetched")
	default:
		t.logger.Warn("Data channel full, dropping tick")
	}
}

// Subscribe adds symbols to watch list
func (t *TwelveDataCollector) Subscribe(symbols []string) error {
	t.mu.Lock()
	t.symbols = append(t.symbols, symbols...)
	t.mu.Unlock()

	t.logger.WithField("symbols", symbols).Info("Subscribed to new symbols")
	return nil
}

// Unsubscribe removes symbols from watch list
func (t *TwelveDataCollector) Unsubscribe(symbols []string) error {
	t.mu.Lock()
	defer t.mu.Unlock()

	// Remove symbols from list
	symbolMap := make(map[string]bool)
	for _, s := range symbols {
		symbolMap[s] = true
	}

	newSymbols := []string{}
	for _, s := range t.symbols {
		if !symbolMap[s] {
			newSymbols = append(newSymbols, s)
		}
	}
	t.symbols = newSymbols

	t.logger.WithField("symbols", symbols).Info("Unsubscribed from symbols")
	return nil
}

// Stop gracefully stops the collector
func (t *TwelveDataCollector) Stop() error {
	t.logger.Info("Stopping Twelve Data collector")
	t.stats.Status = "stopped"

	close(t.stopChan)

	t.logger.Info("Twelve Data collector stopped")
	return nil
}

// GetStats returns current collector statistics
func (t *TwelveDataCollector) GetStats() models.CollectorStats {
	t.stats.Uptime = time.Since(t.startTime)
	return t.stats
}
