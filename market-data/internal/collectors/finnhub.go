package collectors

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"sync"
	"time"

	"github.com/sirupsen/logrus"
	"golang.org/x/time/rate"
	"thales/market-data/internal/models"
)

const (
	finnhubBaseURL      = "https://finnhub.io/api/v1"
	finnhubPollInterval = 60 * time.Second // Poll every 60 seconds
)

// FinnhubCollector collects data from Finnhub REST API
type FinnhubCollector struct {
	*BaseCollector
	apiKey      string
	httpClient  *http.Client
	rateLimiter *rate.Limiter
	mu          sync.RWMutex
	logger      *logrus.Logger
	startTime   time.Time
}

// FinnhubQuoteResponse represents the API response for quote
type FinnhubQuoteResponse struct {
	CurrentPrice  float64 `json:"c"`  // Current price
	Change        float64 `json:"d"`  // Change
	PercentChange float64 `json:"dp"` // Percent change
	High          float64 `json:"h"`  // High price of the day
	Low           float64 `json:"l"`  // Low price of the day
	Open          float64 `json:"o"`  // Open price of the day
	PreviousClose float64 `json:"pc"` // Previous close price
	Timestamp     int64   `json:"t"`  // Timestamp
}

// NewFinnhubCollector creates a new Finnhub collector
func NewFinnhubCollector(apiKey string, symbols []string, requestsPerMinute int) *FinnhubCollector {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	// Default: 60 requests per minute for free tier
	if requestsPerMinute == 0 {
		requestsPerMinute = 60
	}

	return &FinnhubCollector{
		BaseCollector: NewBaseCollector("finnhub", symbols),
		apiKey:        apiKey,
		httpClient: &http.Client{
			Timeout: 10 * time.Second,
		},
		rateLimiter: rate.NewLimiter(rate.Every(60*time.Second/time.Duration(requestsPerMinute)), 1),
		logger:      logger,
		startTime:   time.Now(),
	}
}

// Start begins collecting data from Finnhub API
func (f *FinnhubCollector) Start(ctx context.Context) error {
	f.logger.WithFields(logrus.Fields{
		"collector": f.name,
		"symbols":   f.symbols,
	}).Info("Starting Finnhub collector")

	f.stats.Status = "running"

	// Start polling routine
	go f.pollData(ctx)

	f.logger.Info("Finnhub collector started successfully")
	return nil
}

// pollData continuously polls Finnhub API for each symbol
func (f *FinnhubCollector) pollData(ctx context.Context) {
	ticker := time.NewTicker(finnhubPollInterval)
	defer ticker.Stop()

	// Initial fetch
	f.fetchAllSymbols(ctx)

	for {
		select {
		case <-ctx.Done():
			f.logger.Info("Context cancelled, stopping Finnhub poller")
			return
		case <-f.stopChan:
			f.logger.Info("Stop signal received, stopping Finnhub poller")
			return
		case <-ticker.C:
			f.fetchAllSymbols(ctx)
		}
	}
}

// fetchAllSymbols fetches quote data for all configured symbols
func (f *FinnhubCollector) fetchAllSymbols(ctx context.Context) {
	f.mu.RLock()
	symbols := make([]string, len(f.symbols))
	copy(symbols, f.symbols)
	f.mu.RUnlock()

	for _, symbol := range symbols {
		select {
		case <-ctx.Done():
			return
		default:
			// Rate limit
			if err := f.rateLimiter.Wait(ctx); err != nil {
				f.logger.WithError(err).Error("Rate limiter error")
				continue
			}

			// Fetch quote
			if err := f.fetchSymbol(symbol); err != nil {
				f.stats.MessagesErr++
				f.logger.WithError(err).WithField("symbol", symbol).Error("Failed to fetch symbol")
			} else {
				f.stats.MessagesRecv++
				f.stats.LastMessageTime = time.Now()
			}
		}
	}
}

// fetchSymbol fetches quote data for a single symbol
func (f *FinnhubCollector) fetchSymbol(symbol string) error {
	// Build URL
	url := fmt.Sprintf("%s/quote?symbol=%s&token=%s",
		finnhubBaseURL, symbol, f.apiKey)

	// Make request
	resp, err := f.httpClient.Get(url)
	if err != nil {
		return fmt.Errorf("HTTP request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(resp.Body)
		return fmt.Errorf("API returned status %d: %s", resp.StatusCode, string(body))
	}

	// Parse response
	var quoteResp FinnhubQuoteResponse
	if err := json.NewDecoder(resp.Body).Decode(&quoteResp); err != nil {
		return fmt.Errorf("failed to decode response: %w", err)
	}

	// Check if we got valid data
	if quoteResp.CurrentPrice == 0 {
		return fmt.Errorf("empty response for symbol %s (invalid symbol or rate limit?)", symbol)
	}

	// Create tick data
	tick := &models.TickData{
		Symbol:    symbol,
		Exchange:  "finnhub",
		Price:     quoteResp.CurrentPrice,
		Timestamp: time.Unix(quoteResp.Timestamp, 0),
	}

	// Send to channel (non-blocking)
	select {
	case f.dataChan <- tick:
		f.logger.WithFields(logrus.Fields{
			"symbol": symbol,
			"price":  quoteResp.CurrentPrice,
			"change": quoteResp.Change,
			"change_pct": quoteResp.PercentChange,
		}).Debug("Quote fetched")
	default:
		f.logger.Warn("Data channel full, dropping tick")
	}

	return nil
}

// Subscribe adds symbols to watch list
func (f *FinnhubCollector) Subscribe(symbols []string) error {
	f.mu.Lock()
	f.symbols = append(f.symbols, symbols...)
	f.mu.Unlock()

	f.logger.WithField("symbols", symbols).Info("Subscribed to new symbols")
	return nil
}

// Unsubscribe removes symbols from watch list
func (f *FinnhubCollector) Unsubscribe(symbols []string) error {
	f.mu.Lock()
	defer f.mu.Unlock()

	// Remove symbols from list
	symbolMap := make(map[string]bool)
	for _, s := range symbols {
		symbolMap[s] = true
	}

	newSymbols := []string{}
	for _, s := range f.symbols {
		if !symbolMap[s] {
			newSymbols = append(newSymbols, s)
		}
	}
	f.symbols = newSymbols

	f.logger.WithField("symbols", symbols).Info("Unsubscribed from symbols")
	return nil
}

// Stop gracefully stops the collector
func (f *FinnhubCollector) Stop() error {
	f.logger.Info("Stopping Finnhub collector")
	f.stats.Status = "stopped"

	close(f.stopChan)

	f.logger.Info("Finnhub collector stopped")
	return nil
}

// GetStats returns current collector statistics
func (f *FinnhubCollector) GetStats() models.CollectorStats {
	f.stats.Uptime = time.Since(f.startTime)
	return f.stats
}
