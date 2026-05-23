package scanner

import (
	"context"
	"fmt"
	"sync"
	"time"

	"github.com/google/uuid"
	"github.com/sirupsen/logrus"
	"thales/arbitrage-scanner/internal/models"
)

// TriangularScanner detects triangular arbitrage opportunities within a single exchange
type TriangularScanner struct {
	logger        *logrus.Logger
	prices        map[string]float64 // trading pair -> mid price (e.g., "BTC/USDT" -> 65000)
	mu            sync.RWMutex
	opportunities chan *models.TriangularOpportunity
	exchange      string
	baseCurrencies []string // e.g., ["USDT", "BTC", "ETH"]
	stats         models.ScannerStats
	ctx           context.Context
	cancel        context.CancelFunc
}

// NewTriangularScanner creates a new triangular arbitrage scanner
func NewTriangularScanner(exchange string) *TriangularScanner {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	ctx, cancel := context.WithCancel(context.Background())

	return &TriangularScanner{
		logger:        logger,
		prices:        make(map[string]float64),
		opportunities: make(chan *models.TriangularOpportunity, 1000),
		exchange:      exchange,
		baseCurrencies: []string{"USDT", "BTC", "ETH", "BNB"},
		ctx:           ctx,
		cancel:        cancel,
	}
}

// Start begins the triangular arbitrage scanning
func (t *TriangularScanner) Start() error {
	t.logger.WithField("exchange", t.exchange).Info("Starting triangular arbitrage scanner")

	// Start scanning loop
	go t.scanLoop()

	t.logger.Info("Triangular scanner started successfully")
	return nil
}

// Stop gracefully stops the scanner
func (t *TriangularScanner) Stop() error {
	t.logger.Info("Stopping triangular scanner")
	t.cancel()
	close(t.opportunities)
	return nil
}

// UpdatePrice updates the price for a trading pair
func (t *TriangularScanner) UpdatePrice(pair string, price float64) {
	t.mu.Lock()
	defer t.mu.Unlock()

	t.prices[pair] = price

	t.logger.WithFields(logrus.Fields{
		"pair":  pair,
		"price": price,
	}).Debug("Price updated for triangular scanning")
}

// scanLoop continuously scans for triangular opportunities
func (t *TriangularScanner) scanLoop() {
	ticker := time.NewTicker(200 * time.Millisecond) // Scan every 200ms
	defer ticker.Stop()

	for {
		select {
		case <-t.ctx.Done():
			t.logger.Info("Triangular scan loop stopped")
			return
		case <-ticker.C:
			startTime := time.Now()
			t.scanForTriangularOpportunities()
			t.stats.ScanCycleTime = time.Since(startTime)
			t.stats.LastScanTime = time.Now()
		}
	}
}

// scanForTriangularOpportunities scans for profitable triangular paths
func (t *TriangularScanner) scanForTriangularOpportunities() {
	t.mu.RLock()
	defer t.mu.RUnlock()

	// Example triangular paths:
	// 1. USDT -> BTC -> ETH -> USDT
	// 2. BTC -> ETH -> BNB -> BTC
	// 3. ETH -> USDT -> BTC -> ETH

	for _, baseCurrency := range t.baseCurrencies {
		t.scanPathsFromBase(baseCurrency)
	}
}

// scanPathsFromBase scans triangular paths starting from a base currency
func (t *TriangularScanner) scanPathsFromBase(base string) {
	// Find all currencies that can be traded from base
	availableFromBase := t.getAvailableCurrencies(base)

	for _, currency1 := range availableFromBase {
		if currency1 == base {
			continue
		}

		// Find currencies that can be traded from currency1
		availableFromCurrency1 := t.getAvailableCurrencies(currency1)

		for _, currency2 := range availableFromCurrency1 {
			if currency2 == base || currency2 == currency1 {
				continue
			}

			// Check if we can trade back to base from currency2
			if t.pairExists(currency2, base) {
				// We have a complete triangular path
				t.checkTriangularPath(base, currency1, currency2)
			}
		}
	}
}

// getAvailableCurrencies returns all currencies that can be traded from the given currency
func (t *TriangularScanner) getAvailableCurrencies(from string) []string {
	var currencies []string

	for pair := range t.prices {
		// Check both directions
		if pair[0:len(from)] == from {
			// Forward pair (e.g., BTC/USDT where from=BTC)
			to := pair[len(from)+1:] // Skip the "/"
			currencies = append(currencies, to)
		} else if pair[len(pair)-len(from):] == from {
			// Reverse pair (e.g., USDT/BTC where from=BTC)
			to := pair[:len(pair)-len(from)-1]
			currencies = append(currencies, to)
		}
	}

	return currencies
}

// pairExists checks if a trading pair exists
func (t *TriangularScanner) pairExists(from, to string) bool {
	pair1 := fmt.Sprintf("%s/%s", from, to)
	pair2 := fmt.Sprintf("%s/%s", to, from)

	_, exists1 := t.prices[pair1]
	_, exists2 := t.prices[pair2]

	return exists1 || exists2
}

// getPrice returns the price for converting from one currency to another
func (t *TriangularScanner) getPrice(from, to string) (float64, bool) {
	// Try forward pair
	pair1 := fmt.Sprintf("%s/%s", from, to)
	if price, exists := t.prices[pair1]; exists {
		return price, true
	}

	// Try reverse pair (inverse price)
	pair2 := fmt.Sprintf("%s/%s", to, from)
	if price, exists := t.prices[pair2]; exists {
		if price > 0 {
			return 1.0 / price, true
		}
	}

	return 0, false
}

// checkTriangularPath checks if a triangular path is profitable
func (t *TriangularScanner) checkTriangularPath(base, currency1, currency2 string) {
	// Get prices for each leg of the triangle
	price1, exists1 := t.getPrice(base, currency1)    // base -> currency1
	price2, exists2 := t.getPrice(currency1, currency2) // currency1 -> currency2
	price3, exists3 := t.getPrice(currency2, base)    // currency2 -> base

	if !exists1 || !exists2 || !exists3 {
		return
	}

	// Calculate the final amount after going through the triangle
	// Start with 1 unit of base currency
	startAmount := 1.0
	amount1 := startAmount / price1            // Convert base to currency1
	amount2 := amount1 * price2                // Convert currency1 to currency2
	finalAmount := amount2 * price3            // Convert currency2 back to base

	// Calculate profit
	profit := finalAmount - startAmount
	profitPercent := (profit / startAmount) * 100

	// Account for trading fees (0.1% per trade * 3 trades = 0.3% total)
	tradingFees := 0.003 // 0.3%
	profitAfterFees := profitPercent - (tradingFees * 100)

	// Check if profitable after fees
	if profitAfterFees > 0.1 { // Minimum 0.1% profit
		opportunity := &models.TriangularOpportunity{
			ID:       uuid.New().String(),
			Exchange: t.exchange,
			Path:     []string{base, currency1, currency2, base},
			Prices:   []float64{price1, price2, price3},
			SpreadPercent: profitPercent,
			ProfitAfterFees: profitAfterFees,
			DetectedAt: time.Now(),
		}

		// Send opportunity to channel (non-blocking)
		select {
		case t.opportunities <- opportunity:
			t.stats.OpportunitiesDetected++

			t.logger.WithFields(logrus.Fields{
				"path":   opportunity.Path,
				"profit": fmt.Sprintf("%.2f%%", profitAfterFees),
			}).Info("Triangular arbitrage opportunity detected")
		default:
			t.logger.Warn("Opportunities channel full, dropping triangular opportunity")
		}
	}
}

// GetOpportunities returns the channel for receiving opportunities
func (t *TriangularScanner) GetOpportunities() <-chan *models.TriangularOpportunity {
	return t.opportunities
}

// GetStats returns current scanner statistics
func (t *TriangularScanner) GetStats() models.ScannerStats {
	t.mu.RLock()
	defer t.mu.RUnlock()
	return t.stats
}

// GetExchange returns the exchange this scanner is monitoring
func (t *TriangularScanner) GetExchange() string {
	return t.exchange
}
