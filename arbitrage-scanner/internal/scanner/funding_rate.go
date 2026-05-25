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
	fundingMinProfitThreshold = 0.001        // 0.1% minimum annualized profit
	fundingCheckInterval      = 30 * time.Second
	fundingRateInterval       = 8 * time.Hour // Standard funding interval
)

// FundingRateScanner detects funding rate arbitrage opportunities.
// Strategy: When funding rate is positive, long spot and short perpetual;
// when negative, short spot and long perpetual.
type FundingRateScanner struct {
	logger        *logrus.Logger
	fundingRates  map[string]map[string]*models.FundingRateData // exchange -> symbol -> funding rate
	spotPrices    map[string]map[string]*models.PriceData       // exchange -> symbol -> spot price
	perpPrices    map[string]map[string]*models.PriceData       // exchange -> symbol -> perp price
	fees          map[string]*models.ExchangeFees
	mu            sync.RWMutex
	opportunities chan *models.FundingRateOpportunity
	stats         models.ScannerStats
	ctx           context.Context
	cancel        context.CancelFunc
	exchanges     []string
}

// NewFundingRateScanner creates a new funding rate arbitrage scanner
func NewFundingRateScanner(exchanges []string) *FundingRateScanner {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	ctx, cancel := context.WithCancel(context.Background())

	return &FundingRateScanner{
		logger:        logger,
		fundingRates:  make(map[string]map[string]*models.FundingRateData),
		spotPrices:    make(map[string]map[string]*models.PriceData),
		perpPrices:    make(map[string]map[string]*models.PriceData),
		fees:          make(map[string]*models.ExchangeFees),
		opportunities: make(chan *models.FundingRateOpportunity, 1000),
		ctx:           ctx,
		cancel:        cancel,
		exchanges:     exchanges,
	}
}

// Start begins the funding rate arbitrage scanning
func (f *FundingRateScanner) Start() error {
	f.logger.Info("Starting funding rate arbitrage scanner")

	f.initializeExchangeFees()

	go f.scanLoop()

	f.logger.Info("Funding rate scanner started successfully")
	return nil
}

// Stop gracefully stops the scanner
func (f *FundingRateScanner) Stop() error {
	f.logger.Info("Stopping funding rate scanner")
	f.cancel()
	close(f.opportunities)
	return nil
}

// initializeExchangeFees sets up perpetual trading fees per exchange
func (f *FundingRateScanner) initializeExchangeFees() {
	f.mu.Lock()
	defer f.mu.Unlock()

	f.fees["binance"] = &models.ExchangeFees{
		Exchange: "binance",
		MakerFee: 0.0002, // 0.02%
		TakerFee: 0.0004, // 0.04%
	}

	f.fees["bybit"] = &models.ExchangeFees{
		Exchange: "bybit",
		MakerFee: 0.0001, // 0.01%
		TakerFee: 0.0006, // 0.06%
	}

	f.fees["okx"] = &models.ExchangeFees{
		Exchange: "okx",
		MakerFee: 0.0002, // 0.02%
		TakerFee: 0.0005, // 0.05%
	}

	f.fees["kraken"] = &models.ExchangeFees{
		Exchange: "kraken",
		MakerFee: 0.0002, // 0.02%
		TakerFee: 0.0005, // 0.05%
	}

	// Coinbase has no futures market; kept as spot reference for potential cross-product strategies
	f.fees["coinbase"] = &models.ExchangeFees{
		Exchange: "coinbase",
		MakerFee: 0.004,
		TakerFee: 0.006,
	}

	f.logger.WithField("exchanges", len(f.fees)).Info("Exchange fees initialized for funding rate scanner")
}

// UpdateFundingRate updates the funding rate for a symbol on an exchange
func (f *FundingRateScanner) UpdateFundingRate(data *models.FundingRateData) {
	f.mu.Lock()
	defer f.mu.Unlock()

	if f.fundingRates[data.Exchange] == nil {
		f.fundingRates[data.Exchange] = make(map[string]*models.FundingRateData)
	}

	f.fundingRates[data.Exchange][data.Symbol] = data

	f.logger.WithFields(logrus.Fields{
		"exchange":     data.Exchange,
		"symbol":       data.Symbol,
		"funding_rate": fmt.Sprintf("%.4f%%", data.FundingRate*100),
		"next_funding": data.NextFundingTime,
	}).Debug("Funding rate updated")
}

// UpdateSpotPrice updates the spot price for a symbol on an exchange
func (f *FundingRateScanner) UpdateSpotPrice(priceData *models.PriceData) {
	f.mu.Lock()
	defer f.mu.Unlock()

	if f.spotPrices[priceData.Exchange] == nil {
		f.spotPrices[priceData.Exchange] = make(map[string]*models.PriceData)
	}

	f.spotPrices[priceData.Exchange][priceData.Symbol] = priceData
}

// UpdatePerpPrice updates the perpetual price for a symbol on an exchange
func (f *FundingRateScanner) UpdatePerpPrice(priceData *models.PriceData) {
	f.mu.Lock()
	defer f.mu.Unlock()

	if f.perpPrices[priceData.Exchange] == nil {
		f.perpPrices[priceData.Exchange] = make(map[string]*models.PriceData)
	}

	f.perpPrices[priceData.Exchange][priceData.Symbol] = priceData
}

// scanLoop continuously scans for funding rate arbitrage opportunities
func (f *FundingRateScanner) scanLoop() {
	ticker := time.NewTicker(fundingCheckInterval)
	defer ticker.Stop()

	for {
		select {
		case <-f.ctx.Done():
			f.logger.Info("Funding rate scan loop stopped")
			return
		case <-ticker.C:
			startTime := time.Now()
			f.scanForOpportunities()
			f.stats.ScanCycleTime = time.Since(startTime)
			f.stats.LastScanTime = time.Now()
		}
	}
}

// scanForOpportunities scans all exchanges and symbols for funding rate opportunities
func (f *FundingRateScanner) scanForOpportunities() {
	f.mu.RLock()
	defer f.mu.RUnlock()

	for exchange, rates := range f.fundingRates {
		for symbol, fundingData := range rates {
			f.checkFundingOpportunity(exchange, symbol, fundingData)
		}
	}
}

// checkFundingOpportunity evaluates if a funding rate creates an arbitrage opportunity
func (f *FundingRateScanner) checkFundingOpportunity(exchange, symbol string, fundingData *models.FundingRateData) {
	// Stale funding data produces misleading signals
	if time.Since(fundingData.Timestamp) > time.Hour {
		return
	}

	spotPrice := f.getSpotPrice(exchange, symbol)
	perpPrice := f.getPerpPrice(exchange, symbol)

	if spotPrice == nil || perpPrice == nil {
		return
	}

	// Stale prices can produce phantom opportunities
	if time.Since(spotPrice.Timestamp) > time.Minute || time.Since(perpPrice.Timestamp) > time.Minute {
		return
	}

	basis := (perpPrice.MidPrice - spotPrice.MidPrice) / spotPrice.MidPrice

	fees := f.getFee(exchange)
	totalFees := fees.TakerFee * 4 // Open spot + close spot + open perp + close perp

	// Funding paid every 8 hours = 3×/day = 1095×/year
	annualizedFundingRate := fundingData.FundingRate * 1095

	var strategy string
	var profitAfterFees float64

	if fundingData.FundingRate > 0 {
		strategy = "long_spot_short_perp"
		profitAfterFees = annualizedFundingRate - basis - totalFees
	} else {
		strategy = "short_spot_long_perp"
		profitAfterFees = -annualizedFundingRate + basis - totalFees
	}

	if profitAfterFees > fundingMinProfitThreshold {
		timeToNextFunding := time.Until(fundingData.NextFundingTime)
		if timeToNextFunding < 0 {
			timeToNextFunding = 0
		}

		nextFundingProfit := fundingData.FundingRate - totalFees

		opportunity := &models.FundingRateOpportunity{
			ID:                   uuid.New().String(),
			Exchange:             exchange,
			Symbol:               symbol,
			Strategy:             strategy,
			FundingRate:          fundingData.FundingRate,
			AnnualizedRate:       annualizedFundingRate,
			SpotPrice:            spotPrice.MidPrice,
			PerpPrice:            perpPrice.MidPrice,
			Basis:                basis,
			EstimatedProfit:      nextFundingProfit,
			AnnualizedProfit:     profitAfterFees,
			PredictedFundingRate: fundingData.PredictedFundingRate,
			NextFundingTime:      fundingData.NextFundingTime,
			TimeToNextFunding:    timeToNextFunding,
			DetectedAt:           time.Now(),
		}

		select {
		case f.opportunities <- opportunity:
			f.stats.OpportunitiesDetected++

			f.logger.WithFields(logrus.Fields{
				"exchange":          exchange,
				"symbol":            symbol,
				"funding_rate":      fmt.Sprintf("%.4f%%", fundingData.FundingRate*100),
				"annualized_profit": fmt.Sprintf("%.2f%%", profitAfterFees*100),
				"strategy":          strategy,
				"next_funding":      fundingData.NextFundingTime,
			}).Info("Funding rate arbitrage opportunity detected")
		default:
			f.logger.Warn("Opportunities channel full, dropping funding rate opportunity")
		}
	}
}

// getSpotPrice retrieves the spot price for a symbol
func (f *FundingRateScanner) getSpotPrice(exchange, symbol string) *models.PriceData {
	if prices, exists := f.spotPrices[exchange]; exists {
		if price, exists := prices[symbol]; exists {
			return price
		}
	}
	return nil
}

// getPerpPrice retrieves the perpetual price for a symbol
func (f *FundingRateScanner) getPerpPrice(exchange, symbol string) *models.PriceData {
	if prices, exists := f.perpPrices[exchange]; exists {
		if price, exists := prices[symbol]; exists {
			return price
		}
	}
	return nil
}

// getFee returns the trading fees for an exchange
func (f *FundingRateScanner) getFee(exchange string) *models.ExchangeFees {
	if fee, exists := f.fees[exchange]; exists {
		return fee
	}

	return &models.ExchangeFees{
		Exchange: exchange,
		MakerFee: 0.0005,
		TakerFee: 0.001,
	}
}

// GetOpportunities returns the channel for receiving opportunities
func (f *FundingRateScanner) GetOpportunities() <-chan *models.FundingRateOpportunity {
	return f.opportunities
}

// GetStats returns current scanner statistics
func (f *FundingRateScanner) GetStats() models.ScannerStats {
	f.mu.RLock()
	defer f.mu.RUnlock()
	return f.stats
}

// GetActiveFundingRates returns all current funding rates for monitoring
func (f *FundingRateScanner) GetActiveFundingRates() map[string]map[string]*models.FundingRateData {
	f.mu.RLock()
	defer f.mu.RUnlock()

	result := make(map[string]map[string]*models.FundingRateData)
	for exchange, rates := range f.fundingRates {
		result[exchange] = make(map[string]*models.FundingRateData)
		for symbol, rate := range rates {
			rateCopy := *rate
			result[exchange][symbol] = &rateCopy
		}
	}

	return result
}

// GetHighestFundingRates returns the top N highest funding rate opportunities
func (f *FundingRateScanner) GetHighestFundingRates(limit int) []*models.FundingRateData {
	f.mu.RLock()
	defer f.mu.RUnlock()

	var allRates []*models.FundingRateData

	for _, rates := range f.fundingRates {
		for _, rate := range rates {
			allRates = append(allRates, rate)
		}
	}

	// Bubble sort by absolute funding rate descending
	for i := 0; i < len(allRates)-1; i++ {
		for j := i + 1; j < len(allRates); j++ {
			if absFunding(allRates[j].FundingRate) > absFunding(allRates[i].FundingRate) {
				allRates[i], allRates[j] = allRates[j], allRates[i]
			}
		}
	}

	if len(allRates) > limit {
		allRates = allRates[:limit]
	}

	return allRates
}

// absFunding returns the absolute value of a float64
func absFunding(x float64) float64 {
	if x < 0 {
		return -x
	}
	return x
}
