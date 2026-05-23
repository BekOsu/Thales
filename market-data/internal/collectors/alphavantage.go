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
	alphaVantageBaseURL = "https://www.alphavantage.co/query"
	alphaPollingInterval = 60 * time.Second // Poll every 60 seconds
)

// AlphaVantageCollector collects data from Alpha Vantage REST API
type AlphaVantageCollector struct {
	*BaseCollector
	apiKey      string
	httpClient  *http.Client
	rateLimiter *rate.Limiter
	mu          sync.RWMutex
	logger      *logrus.Logger
	startTime   time.Time
}

// AlphaVantageQuoteResponse represents the API response
type AlphaVantageQuoteResponse struct {
	GlobalQuote struct {
		Symbol           string `json:"01. symbol"`
		Open             string `json:"02. open"`
		High             string `json:"03. high"`
		Low              string `json:"04. low"`
		Price            string `json:"05. price"`
		Volume           string `json:"06. volume"`
		LatestTradingDay string `json:"07. latest trading day"`
		PreviousClose    string `json:"08. previous close"`
		Change           string `json:"09. change"`
		ChangePercent    string `json:"10. change percent"`
	} `json:"Global Quote"`
}

// NewAlphaVantageCollector creates a new Alpha Vantage collector
func NewAlphaVantageCollector(apiKey string, symbols []string, requestsPerMinute int) *AlphaVantageCollector {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	// Create rate limiter (default: 5 requests per minute for free tier)
	if requestsPerMinute == 0 {
		requestsPerMinute = 5 // Conservative default
	}

	return &AlphaVantageCollector{
		BaseCollector: NewBaseCollector("alphavantage", symbols),
		apiKey:        apiKey,
		httpClient: &http.Client{
			Timeout: 10 * time.Second,
		},
		rateLimiter: rate.NewLimiter(rate.Every(60*time.Second/time.Duration(requestsPerMinute)), 1),
		logger:      logger,
		startTime:   time.Now(),
	}
}

// Start begins collecting data from Alpha Vantage API
func (a *AlphaVantageCollector) Start(ctx context.Context) error {
	a.logger.WithFields(logrus.Fields{
		"collector": a.name,
		"symbols":   a.symbols,
	}).Info("Starting Alpha Vantage collector")

	a.stats.Status = "running"

	// Start polling routine
	go a.pollData(ctx)

	a.logger.Info("Alpha Vantage collector started successfully")
	return nil
}

// pollData continuously polls Alpha Vantage API for each symbol
func (a *AlphaVantageCollector) pollData(ctx context.Context) {
	ticker := time.NewTicker(alphaPollingInterval)
	defer ticker.Stop()

	// Initial fetch
	a.fetchAllSymbols(ctx)

	for {
		select {
		case <-ctx.Done():
			a.logger.Info("Context cancelled, stopping Alpha Vantage poller")
			return
		case <-a.stopChan:
			a.logger.Info("Stop signal received, stopping Alpha Vantage poller")
			return
		case <-ticker.C:
			a.fetchAllSymbols(ctx)
		}
	}
}

// fetchAllSymbols fetches quote data for all configured symbols
func (a *AlphaVantageCollector) fetchAllSymbols(ctx context.Context) {
	a.mu.RLock()
	symbols := make([]string, len(a.symbols))
	copy(symbols, a.symbols)
	a.mu.RUnlock()

	for _, symbol := range symbols {
		select {
		case <-ctx.Done():
			return
		default:
			// Rate limit
			if err := a.rateLimiter.Wait(ctx); err != nil {
				a.logger.WithError(err).Error("Rate limiter error")
				continue
			}

			// Fetch quote
			if err := a.fetchSymbol(symbol); err != nil {
				a.stats.MessagesErr++
				a.logger.WithError(err).WithField("symbol", symbol).Error("Failed to fetch symbol")
			} else {
				a.stats.MessagesRecv++
				a.stats.LastMessageTime = time.Now()
			}
		}
	}
}

// fetchSymbol fetches quote data for a single symbol
func (a *AlphaVantageCollector) fetchSymbol(symbol string) error {
	// Build URL
	url := fmt.Sprintf("%s?function=GLOBAL_QUOTE&symbol=%s&apikey=%s",
		alphaVantageBaseURL, symbol, a.apiKey)

	// Make request
	resp, err := a.httpClient.Get(url)
	if err != nil {
		return fmt.Errorf("HTTP request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(resp.Body)
		return fmt.Errorf("API returned status %d: %s", resp.StatusCode, string(body))
	}

	// Parse response
	var quoteResp AlphaVantageQuoteResponse
	if err := json.NewDecoder(resp.Body).Decode(&quoteResp); err != nil {
		return fmt.Errorf("failed to decode response: %w", err)
	}

	// Check if we got valid data
	if quoteResp.GlobalQuote.Symbol == "" {
		return fmt.Errorf("empty response for symbol %s (rate limit?)", symbol)
	}

	// Parse price
	price := parseFloat(quoteResp.GlobalQuote.Price)
	volume := parseFloat(quoteResp.GlobalQuote.Volume)

	// Create tick data
	tick := &models.TickData{
		Symbol:    symbol,
		Exchange:  "alphavantage",
		Price:     price,
		Volume:    volume,
		Timestamp: time.Now(),
	}

	// Send to channel (non-blocking)
	select {
	case a.dataChan <- tick:
		a.logger.WithFields(logrus.Fields{
			"symbol": symbol,
			"price":  price,
			"volume": volume,
		}).Debug("Quote fetched")
	default:
		a.logger.Warn("Data channel full, dropping tick")
	}

	return nil
}

// parseFloat safely parses string to float64
func parseFloat(s string) float64 {
	var f float64
	fmt.Sscanf(s, "%f", &f)
	return f
}

// Subscribe adds symbols to watch list
func (a *AlphaVantageCollector) Subscribe(symbols []string) error {
	a.mu.Lock()
	a.symbols = append(a.symbols, symbols...)
	a.mu.Unlock()

	a.logger.WithField("symbols", symbols).Info("Subscribed to new symbols")
	return nil
}

// Unsubscribe removes symbols from watch list
func (a *AlphaVantageCollector) Unsubscribe(symbols []string) error {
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

	a.logger.WithField("symbols", symbols).Info("Unsubscribed from symbols")
	return nil
}

// Stop gracefully stops the collector
func (a *AlphaVantageCollector) Stop() error {
	a.logger.Info("Stopping Alpha Vantage collector")
	a.stats.Status = "stopped"

	close(a.stopChan)

	a.logger.Info("Alpha Vantage collector stopped")
	return nil
}

// GetStats returns current collector statistics
func (a *AlphaVantageCollector) GetStats() models.CollectorStats {
	a.stats.Uptime = time.Since(a.startTime)
	return a.stats
}
