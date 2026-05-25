package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/joho/godotenv"
	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promauto"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	"github.com/sirupsen/logrus"
	"thales/arbitrage-scanner/internal/cache"
	"thales/arbitrage-scanner/internal/models"
	"thales/arbitrage-scanner/internal/scanner"
	"thales/arbitrage-scanner/internal/storage"
)

var (
	logger = logrus.New()

	// Prometheus metrics
	opportunitiesDetected = promauto.NewCounterVec(
		prometheus.CounterOpts{
			Name: "arbitrage_opportunities_detected_total",
			Help: "Total number of arbitrage opportunities detected",
		},
		[]string{"type"},
	)

	scanCycleDuration = promauto.NewHistogramVec(
		prometheus.HistogramOpts{
			Name:    "arbitrage_scan_cycle_duration_seconds",
			Help:    "Duration of arbitrage scan cycles",
			Buckets: []float64{0.01, 0.05, 0.1, 0.2, 0.5, 1.0},
		},
		[]string{"scanner"},
	)

	activePriceFeeds = promauto.NewGauge(
		prometheus.GaugeOpts{
			Name: "arbitrage_active_price_feeds",
			Help: "Number of active price feeds",
		},
	)
)

type Config struct {
	ServerPort          string
	RedisURL            string
	DatabaseURL         string
	EnableCrossExchange bool
	EnableTriangular    bool
	EnableFundingRate   bool
	Exchanges           []string
	Symbols             []string
}

func loadConfig() *Config {
	// Load .env file if it exists
	_ = godotenv.Load()

	return &Config{
		ServerPort:          getEnv("SERVER_PORT", "8084"),
		RedisURL:            getEnv("REDIS_URL", "redis://localhost:6379/0"),
		DatabaseURL:         getEnv("DATABASE_URL", "postgres://postgres:postgres@localhost:5432/unifyai?sslmode=disable"),
		EnableCrossExchange: getEnv("ENABLE_CROSS_EXCHANGE", "true") == "true",
		EnableTriangular:    getEnv("ENABLE_TRIANGULAR", "true") == "true",
		EnableFundingRate:   getEnvBool("ENABLE_FUNDING_RATE", false),
		Exchanges:           strings.Split(getEnv("EXCHANGES", "binance,coinbase,kraken"), ","),
		Symbols:             strings.Split(getEnv("SYMBOLS", "BTC/USDT,ETH/USDT,BNB/USDT"), ","),
	}
}

func getEnv(key, defaultValue string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return defaultValue
}

func getEnvBool(key string, defaultValue bool) bool {
	value := os.Getenv(key)
	if value == "" {
		return defaultValue
	}
	return value == "true" || value == "1"
}

func main() {
	// Setup logger
	logger.SetFormatter(&logrus.JSONFormatter{})
	logger.SetLevel(logrus.InfoLevel)

	logger.Info("Starting Arbitrage Scanner Service")

	// Load configuration
	config := loadConfig()
	logger.WithFields(logrus.Fields{
		"cross_exchange": config.EnableCrossExchange,
		"triangular":     config.EnableTriangular,
		"exchanges":      len(config.Exchanges),
		"symbols":        len(config.Symbols),
	}).Info("Configuration loaded")

	// Initialize Redis client
	redisClient, err := cache.NewRedisClient(config.RedisURL)
	if err != nil {
		logger.WithError(err).Fatal("Failed to connect to Redis")
	}
	defer redisClient.Close()

	// Initialize TimescaleDB storage
	dbStorage, err := storage.NewTimescaleStorage(config.DatabaseURL)
	if err != nil {
		logger.WithError(err).Fatal("Failed to connect to TimescaleDB")
	}
	defer dbStorage.Close()

	// Create context for graceful shutdown
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()

	// Initialize scanners
	var crossExchangeScanner *scanner.CrossExchangeScanner
	var triangularScanners []*scanner.TriangularScanner
	var fundingRateScanner *scanner.FundingRateScanner

	if config.EnableCrossExchange {
		crossExchangeScanner = scanner.NewCrossExchangeScanner()
		if err := crossExchangeScanner.Start(); err != nil {
			logger.WithError(err).Fatal("Failed to start cross-exchange scanner")
		}
		logger.Info("Cross-exchange scanner started")
	}

	if config.EnableTriangular {
		for _, exchange := range config.Exchanges {
			triangularScanner := scanner.NewTriangularScanner(exchange)
			if err := triangularScanner.Start(); err != nil {
				logger.WithError(err).Warn("Failed to start triangular scanner for exchange", "exchange", exchange)
				continue
			}
			triangularScanners = append(triangularScanners, triangularScanner)
			logger.WithField("exchange", exchange).Info("Triangular scanner started")
		}
	}

	if config.EnableFundingRate {
		fundingRateScanner = scanner.NewFundingRateScanner([]string{"binance", "bybit", "okx", "kraken"})
		if err := fundingRateScanner.Start(); err != nil {
			logger.WithError(err).Warn("Failed to start funding rate scanner")
		} else {
			logger.Info("Funding rate scanner started")
		}
	}

	// Subscribe to price updates from Market Data Service
	priceHandler := func(priceData *models.PriceData) {
		activePriceFeeds.Inc()
		defer activePriceFeeds.Dec()

		// Feed to cross-exchange scanner
		if config.EnableCrossExchange && crossExchangeScanner != nil {
			crossExchangeScanner.UpdatePrice(priceData)
		}

		// Feed to triangular scanners
		if config.EnableTriangular {
			for _, ts := range triangularScanners {
				if ts != nil && priceData.Exchange == ts.GetExchange() {
					// Convert to mid price for triangular scanning
					midPrice := (priceData.Bid + priceData.Ask) / 2.0
					ts.UpdatePrice(priceData.Symbol, midPrice)
				}
			}
		}
	}

	// Subscribe to Redis price channels
	if err := redisClient.SubscribeToPrices(config.Exchanges, config.Symbols, priceHandler); err != nil {
		logger.WithError(err).Fatal("Failed to subscribe to price updates")
	}

	// Start opportunity processors
	if config.EnableCrossExchange && crossExchangeScanner != nil {
		go processCrossExchangeOpportunities(ctx, crossExchangeScanner, redisClient, dbStorage)
	}

	if config.EnableTriangular {
		for _, ts := range triangularScanners {
			go processTriangularOpportunities(ctx, ts, redisClient, dbStorage)
		}
	}

	if config.EnableFundingRate && fundingRateScanner != nil {
		go processFundingRateOpportunities(ctx, fundingRateScanner, redisClient)
		go pollBinanceFundingRates(ctx, fundingRateScanner)
	}

	// Start opportunity expiration cleanup (every 30 seconds)
	go func() {
		ticker := time.NewTicker(30 * time.Second)
		defer ticker.Stop()

		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				expired, err := dbStorage.ExpireOldOpportunities(60) // 60 seconds TTL
				if err != nil {
					logger.WithError(err).Error("Failed to expire old opportunities")
				} else if expired > 0 {
					logger.WithField("count", expired).Info("Expired old opportunities")
				}
			}
		}
	}()

	// Setup HTTP server
	mux := http.NewServeMux()

	// Health check endpoint
	mux.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		fmt.Fprintf(w, `{"status":"healthy","service":"arbitrage-scanner"}`)
	})

	// Stats endpoint
	mux.HandleFunc("/stats", func(w http.ResponseWriter, r *http.Request) {
		stats := make(map[string]interface{})

		if config.EnableCrossExchange && crossExchangeScanner != nil {
			stats["cross_exchange"] = crossExchangeScanner.GetStats()
		}

		if config.EnableTriangular {
			triangularStats := make(map[string]interface{})
			for _, ts := range triangularScanners {
				if ts != nil {
					triangularStats[ts.GetExchange()] = ts.GetStats()
				}
			}
			stats["triangular"] = triangularStats
		}

		// Database stats
		dbStats, err := dbStorage.GetOpportunityStats()
		if err != nil {
			logger.WithError(err).Error("Failed to get database stats")
		} else {
			stats["database"] = dbStats
		}

		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"stats":%v}`, stats)
	})

	// Active opportunities endpoint
	mux.HandleFunc("/opportunities/active", func(w http.ResponseWriter, r *http.Request) {
		opportunities, err := dbStorage.GetActiveOpportunities()
		if err != nil {
			logger.WithError(err).Error("Failed to get active opportunities")
			http.Error(w, "Failed to get opportunities", http.StatusInternalServerError)
			return
		}

		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"opportunities":%v,"count":%d}`, opportunities, len(opportunities))
	})

	// Recent opportunities endpoint
	mux.HandleFunc("/opportunities/recent", func(w http.ResponseWriter, r *http.Request) {
		opportunities, err := dbStorage.GetRecentOpportunities(50)
		if err != nil {
			logger.WithError(err).Error("Failed to get recent opportunities")
			http.Error(w, "Failed to get opportunities", http.StatusInternalServerError)
			return
		}

		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"opportunities":%v,"count":%d}`, opportunities, len(opportunities))
	})

	// Prometheus metrics endpoint
	mux.Handle("/metrics", promhttp.Handler())

	// Start HTTP server
	server := &http.Server{
		Addr:         ":" + config.ServerPort,
		Handler:      mux,
		ReadTimeout:  15 * time.Second,
		WriteTimeout: 15 * time.Second,
		IdleTimeout:  60 * time.Second,
	}

	go func() {
		logger.WithField("port", config.ServerPort).Info("HTTP server starting")
		if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			logger.WithError(err).Fatal("Failed to start HTTP server")
		}
	}()

	// Wait for interrupt signal
	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)
	<-sigChan

	logger.Info("Shutting down gracefully...")

	// Shutdown HTTP server
	shutdownCtx, shutdownCancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer shutdownCancel()

	if err := server.Shutdown(shutdownCtx); err != nil {
		logger.WithError(err).Error("HTTP server shutdown error")
	}

	// Stop scanners
	if config.EnableCrossExchange && crossExchangeScanner != nil {
		crossExchangeScanner.Stop()
	}

	for _, ts := range triangularScanners {
		if ts != nil {
			ts.Stop()
		}
	}

	if config.EnableFundingRate && fundingRateScanner != nil {
		fundingRateScanner.Stop()
	}

	// Cancel context
	cancel()

	logger.Info("Arbitrage Scanner Service stopped")
}

// processCrossExchangeOpportunities processes opportunities from cross-exchange scanner
func processCrossExchangeOpportunities(
	ctx context.Context,
	scanner *scanner.CrossExchangeScanner,
	redis *cache.RedisClient,
	db *storage.TimescaleStorage,
) {
	for {
		select {
		case <-ctx.Done():
			return
		case opp := <-scanner.GetOpportunities():
			if opp == nil {
				continue
			}

			// Record metric
			opportunitiesDetected.WithLabelValues("cross-exchange").Inc()

			// Save to database
			if err := db.SaveOpportunity(opp); err != nil {
				logger.WithError(err).Error("Failed to save cross-exchange opportunity to database")
			}

			// Append to Redis Stream for real-time SSE broadcasting and replay
			opp.Type = "cross_exchange"
			if err := redis.AddToStream(opp); err != nil {
				logger.WithError(err).Error("Failed to add cross-exchange opportunity to stream")
			}

			// Cache the opportunity
			if err := redis.CacheOpportunity(opp, 60*time.Second); err != nil {
				logger.WithError(err).Error("Failed to cache cross-exchange opportunity")
			}

			logger.WithFields(logrus.Fields{
				"id":            opp.ID,
				"symbol":        opp.Symbol,
				"buy_exchange":  opp.BuyExchange,
				"sell_exchange": opp.SellExchange,
				"profit":        fmt.Sprintf("%.2f%%", opp.ProfitAfterFees),
			}).Info("Cross-exchange opportunity processed")
		}
	}
}

// processTriangularOpportunities processes opportunities from triangular scanner
func processTriangularOpportunities(
	ctx context.Context,
	scanner *scanner.TriangularScanner,
	redis *cache.RedisClient,
	db *storage.TimescaleStorage,
) {
	for {
		select {
		case <-ctx.Done():
			return
		case opp := <-scanner.GetOpportunities():
			if opp == nil {
				continue
			}

			// Record metric
			opportunitiesDetected.WithLabelValues("triangular").Inc()

			opp.Type = "triangular"
			if err := redis.AddToStream(opp); err != nil {
				logger.WithError(err).Error("Failed to add triangular opportunity to stream")
			}

			logger.WithFields(logrus.Fields{
				"id":       opp.ID,
				"exchange": opp.Exchange,
				"path":     opp.Path,
				"profit":   fmt.Sprintf("%.2f%%", opp.ProfitAfterFees),
			}).Info("Triangular opportunity processed")
		}
	}
}

// processFundingRateOpportunities processes opportunities from the funding rate scanner
func processFundingRateOpportunities(
	ctx context.Context,
	s *scanner.FundingRateScanner,
	redis *cache.RedisClient,
) {
	for {
		select {
		case <-ctx.Done():
			return
		case opp := <-s.GetOpportunities():
			if opp == nil {
				continue
			}

			opportunitiesDetected.WithLabelValues("funding_rate").Inc()

			opp.Type = "funding_rate"
			if err := redis.AddToStream(opp); err != nil {
				logger.WithError(err).Error("Failed to add funding rate opportunity to stream")
			}

			logger.WithFields(logrus.Fields{
				"id":                opp.ID,
				"exchange":          opp.Exchange,
				"symbol":            opp.Symbol,
				"strategy":          opp.Strategy,
				"annualized_profit": fmt.Sprintf("%.2f%%", opp.AnnualizedProfit*100),
			}).Info("Funding rate opportunity processed")
		}
	}
}

// pollBinanceFundingRates fetches funding rates and prices from Binance every 30s
func pollBinanceFundingRates(ctx context.Context, s *scanner.FundingRateScanner) {
	ticker := time.NewTicker(30 * time.Second)
	defer ticker.Stop()

	symbols := []string{"BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT"}

	do := func() {
		client := &http.Client{Timeout: 10 * time.Second}

		// Fetch funding rates from Binance Futures
		resp, err := client.Get("https://fapi.binance.com/fapi/v1/premiumIndex")
		if err != nil {
			logger.WithError(err).Warn("Failed to fetch Binance funding rates")
			return
		}
		defer resp.Body.Close()

		var fundingData []struct {
			Symbol          string `json:"symbol"`
			LastFundingRate string `json:"lastFundingRate"`
			NextFundingTime int64  `json:"nextFundingTime"`
		}
		if err := json.NewDecoder(resp.Body).Decode(&fundingData); err != nil {
			logger.WithError(err).Warn("Failed to decode funding rate response")
			return
		}

		for _, fd := range fundingData {
			if !containsSymbol(symbols, fd.Symbol) {
				continue
			}
			rate, _ := strconv.ParseFloat(fd.LastFundingRate, 64)
			nextTime := time.Unix(fd.NextFundingTime/1000, 0)
			s.UpdateFundingRate(&models.FundingRateData{
				Exchange:        "binance",
				Symbol:          fd.Symbol,
				FundingRate:     rate,
				NextFundingTime: nextTime,
				Timestamp:       time.Now(),
			})
		}

		// Fetch perp book tickers
		perpResp, err := client.Get("https://fapi.binance.com/fapi/v1/ticker/bookTicker")
		if err == nil {
			defer perpResp.Body.Close()
			var tickers []struct {
				Symbol   string `json:"symbol"`
				BidPrice string `json:"bidPrice"`
				AskPrice string `json:"askPrice"`
			}
			if json.NewDecoder(perpResp.Body).Decode(&tickers) == nil {
				for _, t := range tickers {
					if !containsSymbol(symbols, t.Symbol) {
						continue
					}
					bid, _ := strconv.ParseFloat(t.BidPrice, 64)
					ask, _ := strconv.ParseFloat(t.AskPrice, 64)
					s.UpdatePerpPrice(&models.PriceData{
						Exchange:  "binance",
						Symbol:    t.Symbol,
						Bid:       bid,
						Ask:       ask,
						MidPrice:  (bid + ask) / 2,
						Timestamp: time.Now(),
					})
				}
			}
		}

		// Fetch spot book tickers
		spotResp, err := client.Get("https://api.binance.com/api/v3/ticker/bookTicker")
		if err == nil {
			defer spotResp.Body.Close()
			var tickers []struct {
				Symbol   string `json:"symbol"`
				BidPrice string `json:"bidPrice"`
				AskPrice string `json:"askPrice"`
			}
			if json.NewDecoder(spotResp.Body).Decode(&tickers) == nil {
				for _, t := range tickers {
					if !containsSymbol(symbols, t.Symbol) {
						continue
					}
					bid, _ := strconv.ParseFloat(t.BidPrice, 64)
					ask, _ := strconv.ParseFloat(t.AskPrice, 64)
					s.UpdateSpotPrice(&models.PriceData{
						Exchange:  "binance",
						Symbol:    t.Symbol,
						Bid:       bid,
						Ask:       ask,
						MidPrice:  (bid + ask) / 2,
						Timestamp: time.Now(),
					})
				}
			}
		}
	}

	do() // run immediately on start
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			do()
		}
	}
}

func containsSymbol(symbols []string, s string) bool {
	for _, sym := range symbols {
		if sym == s {
			return true
		}
	}
	return false
}
