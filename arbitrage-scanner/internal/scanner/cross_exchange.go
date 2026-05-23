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

const (
	minProfitThreshold = 0.001 // 0.1% minimum profit after fees
	opportunityTTL     = 60    // seconds
)

// CrossExchangeScanner detects arbitrage opportunities across different exchanges
type CrossExchangeScanner struct {
	logger        *logrus.Logger
	prices        map[string]map[string]*models.PriceData // exchange -> symbol -> price
	fees          map[string]*models.ExchangeFees
	mu            sync.RWMutex
	opportunities chan *models.ArbitrageOpportunity
	stats         models.ScannerStats
	ctx           context.Context
	cancel        context.CancelFunc
}

// NewCrossExchangeScanner creates a new cross-exchange scanner
func NewCrossExchangeScanner() *CrossExchangeScanner {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	ctx, cancel := context.WithCancel(context.Background())

	return &CrossExchangeScanner{
		logger:        logger,
		prices:        make(map[string]map[string]*models.PriceData),
		fees:          make(map[string]*models.ExchangeFees),
		opportunities: make(chan *models.ArbitrageOpportunity, 1000),
		ctx:           ctx,
		cancel:        cancel,
	}
}

// Start begins the arbitrage scanning process
func (s *CrossExchangeScanner) Start() error {
	s.logger.Info("Starting cross-exchange arbitrage scanner")

	// Initialize exchange fees
	s.initializeExchangeFees()

	// Start scanning loop
	go s.scanLoop()

	s.logger.Info("Cross-exchange scanner started successfully")
	return nil
}

// Stop gracefully stops the scanner
func (s *CrossExchangeScanner) Stop() error {
	s.logger.Info("Stopping cross-exchange scanner")
	s.cancel()
	close(s.opportunities)
	return nil
}

// UpdatePrice updates the price data for a symbol on an exchange
func (s *CrossExchangeScanner) UpdatePrice(priceData *models.PriceData) {
	s.mu.Lock()
	defer s.mu.Unlock()

	// Initialize exchange map if needed
	if s.prices[priceData.Exchange] == nil {
		s.prices[priceData.Exchange] = make(map[string]*models.PriceData)
	}

	// Update price
	s.prices[priceData.Exchange][priceData.Symbol] = priceData

	s.logger.WithFields(logrus.Fields{
		"exchange": priceData.Exchange,
		"symbol":   priceData.Symbol,
		"bid":      priceData.Bid,
		"ask":      priceData.Ask,
	}).Debug("Price updated")
}

// initializeExchangeFees sets up trading fees for each exchange
func (s *CrossExchangeScanner) initializeExchangeFees() {
	s.mu.Lock()
	defer s.mu.Unlock()

	// Binance fees
	s.fees["binance"] = &models.ExchangeFees{
		Exchange:   "binance",
		MakerFee:   0.001,  // 0.1%
		TakerFee:   0.001,  // 0.1%
		WithdrawFee: 0.0005, // 0.05%
	}

	// Coinbase fees (higher)
	s.fees["coinbase"] = &models.ExchangeFees{
		Exchange:   "coinbase",
		MakerFee:   0.004, // 0.4%
		TakerFee:   0.006, // 0.6%
		WithdrawFee: 0.001, // 0.1%
	}

	// Kraken fees
	s.fees["kraken"] = &models.ExchangeFees{
		Exchange:   "kraken",
		MakerFee:   0.0016, // 0.16%
		TakerFee:   0.0026, // 0.26%
		WithdrawFee: 0.0009, // 0.09%
	}

	// Capital.com (CFD trading, different fee structure)
	s.fees["capital.com"] = &models.ExchangeFees{
		Exchange:   "capital.com",
		MakerFee:   0.001, // 0.1% spread
		TakerFee:   0.001,
		WithdrawFee: 0,
	}

	// Alpaca (commission-free for stocks)
	s.fees["alpaca"] = &models.ExchangeFees{
		Exchange:   "alpaca",
		MakerFee:   0, // Commission-free
		TakerFee:   0,
		WithdrawFee: 0,
	}

	s.logger.WithField("exchanges", len(s.fees)).Info("Exchange fees initialized")
}

// scanLoop continuously scans for arbitrage opportunities
func (s *CrossExchangeScanner) scanLoop() {
	ticker := time.NewTicker(100 * time.Millisecond) // Scan every 100ms for <100ms target
	defer ticker.Stop()

	for {
		select {
		case <-s.ctx.Done():
			s.logger.Info("Scan loop stopped")
			return
		case <-ticker.C:
			startTime := time.Now()
			s.scanForOpportunities()
			s.stats.ScanCycleTime = time.Since(startTime)
			s.stats.LastScanTime = time.Now()
		}
	}
}

// scanForOpportunities scans all symbol pairs across exchanges
func (s *CrossExchangeScanner) scanForOpportunities() {
	s.mu.RLock()
	defer s.mu.RUnlock()

	// Get all unique symbols
	symbols := s.getAllSymbols()

	// For each symbol, compare prices across exchanges
	for _, symbol := range symbols {
		s.scanSymbol(symbol)
	}
}

// getAllSymbols returns a list of all tracked symbols
func (s *CrossExchangeScanner) getAllSymbols() []string {
	symbolSet := make(map[string]bool)

	for _, exchangePrices := range s.prices {
		for symbol := range exchangePrices {
			symbolSet[symbol] = true
		}
	}

	symbols := make([]string, 0, len(symbolSet))
	for symbol := range symbolSet {
		symbols = append(symbols, symbol)
	}

	return symbols
}

// scanSymbol checks for arbitrage opportunities for a specific symbol
func (s *CrossExchangeScanner) scanSymbol(symbol string) {
	// Collect prices from all exchanges for this symbol
	var exchangePrices []*models.PriceData

	for _, prices := range s.prices {
		if price, exists := prices[symbol]; exists {
			// Check if price is recent (within last 10 seconds)
			if time.Since(price.Timestamp) < 10*time.Second {
				exchangePrices = append(exchangePrices, price)
			}
		}
	}

	// Need at least 2 exchanges to compare
	if len(exchangePrices) < 2 {
		return
	}

	// Find best buy (lowest ask) and best sell (highest bid)
	var bestBuy, bestSell *models.PriceData

	for _, price := range exchangePrices {
		// Best place to buy (lowest ask price)
		if bestBuy == nil || price.Ask < bestBuy.Ask {
			if price.Ask > 0 { // Valid ask price
				bestBuy = price
			}
		}

		// Best place to sell (highest bid price)
		if bestSell == nil || price.Bid > bestSell.Bid {
			if price.Bid > 0 { // Valid bid price
				bestSell = price
			}
		}
	}

	// Check if we found valid prices
	if bestBuy == nil || bestSell == nil || bestBuy.Exchange == bestSell.Exchange {
		return
	}

	// Calculate spread
	spread := (bestSell.Bid - bestBuy.Ask) / bestBuy.Ask

	// Calculate profit after fees
	buyFee := s.getFee(bestBuy.Exchange)
	sellFee := s.getFee(bestSell.Exchange)
	totalFees := buyFee.TakerFee + sellFee.TakerFee + buyFee.WithdrawFee

	profitAfterFees := spread - totalFees

	// Check if profitable
	if profitAfterFees > minProfitThreshold {
		opportunity := &models.ArbitrageOpportunity{
			ID:              uuid.New().String(),
			Type:            "cross-exchange",
			Symbol:          symbol,
			BuyExchange:     bestBuy.Exchange,
			SellExchange:    bestSell.Exchange,
			BuyPrice:        bestBuy.Ask,
			SellPrice:       bestSell.Bid,
			SpreadPercent:   spread * 100, // Convert to percentage
			ProfitAfterFees: profitAfterFees * 100,
			DetectedAt:      time.Now(),
			Executed:        false,
		}

		// Send opportunity to channel (non-blocking)
		select {
		case s.opportunities <- opportunity:
			s.stats.OpportunitiesDetected++

			// Track max spread
			if spread > s.stats.MaxSpread {
				s.stats.MaxSpread = spread
			}

			s.logger.WithFields(logrus.Fields{
				"symbol":       symbol,
				"buy_exchange": bestBuy.Exchange,
				"sell_exchange": bestSell.Exchange,
				"spread":       fmt.Sprintf("%.2f%%", spread*100),
				"profit":       fmt.Sprintf("%.2f%%", profitAfterFees*100),
			}).Info("Arbitrage opportunity detected")
		default:
			s.logger.Warn("Opportunities channel full, dropping opportunity")
		}
	}
}

// getFee returns the trading fees for an exchange
func (s *CrossExchangeScanner) getFee(exchange string) *models.ExchangeFees {
	if fee, exists := s.fees[exchange]; exists {
		return fee
	}

	// Default fees if exchange not found
	return &models.ExchangeFees{
		Exchange:   exchange,
		MakerFee:   0.002,
		TakerFee:   0.002,
		WithdrawFee: 0.001,
	}
}

// GetOpportunities returns the channel for receiving opportunities
func (s *CrossExchangeScanner) GetOpportunities() <-chan *models.ArbitrageOpportunity {
	return s.opportunities
}

// GetStats returns current scanner statistics
func (s *CrossExchangeScanner) GetStats() models.ScannerStats {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.stats
}

// GetActivePrices returns current price data for monitoring
func (s *CrossExchangeScanner) GetActivePrices() map[string]map[string]*models.PriceData {
	s.mu.RLock()
	defer s.mu.RUnlock()

	// Deep copy to avoid race conditions
	result := make(map[string]map[string]*models.PriceData)
	for exchange, prices := range s.prices {
		result[exchange] = make(map[string]*models.PriceData)
		for symbol, price := range prices {
			priceCopy := *price
			result[exchange][symbol] = &priceCopy
		}
	}

	return result
}
