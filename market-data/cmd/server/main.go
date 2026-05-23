package main

import (
	"context"
	"fmt"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/joho/godotenv"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	"github.com/sirupsen/logrus"
	"thales/market-data/internal/cache"
	"thales/market-data/internal/collectors"
	"thales/market-data/internal/storage"
)

var (
	logger = logrus.New()
)

func init() {
	// Configure logger
	logger.SetFormatter(&logrus.JSONFormatter{})
	logger.SetLevel(logrus.InfoLevel)

	// Load environment variables
	if err := godotenv.Load(); err != nil {
		logger.Warn("No .env file found, using environment variables")
	}
}

func main() {
	logger.Info("Starting Market Data Service")

	// Read configuration from environment
	config := loadConfig()

	// Initialize Redis cache
	redisCache, err := cache.NewRedisCache(config.RedisURL)
	if err != nil {
		logger.WithError(err).Fatal("Failed to initialize Redis cache")
	}
	defer redisCache.Close()

	// Initialize TimescaleDB storage
	timescaleStorage, err := storage.NewTimescaleStorage(config.DatabaseURL)
	if err != nil {
		logger.WithError(err).Fatal("Failed to initialize TimescaleDB storage")
	}
	defer timescaleStorage.Close()

	// Initialize QuestDB storage (optional)
	var questdbStorage *storage.QuestDBStorage
	if config.QuestDBEnabled {
		qs, err := storage.NewQuestDBStorage(config.QuestDBHost, config.QuestDBPort)
		if err != nil {
			logger.WithError(err).Warn("QuestDB unavailable, tick writes to QuestDB disabled")
		} else {
			questdbStorage = qs
			defer questdbStorage.Close()
			logger.Info("QuestDB storage initialized")
		}
	}

	// Create collector manager
	manager := collectors.NewManager(&collectors.ManagerConfig{
		Cache:         redisCache,
		Storage:       timescaleStorage,
		QuestDB:       questdbStorage,
		BatchSize:     100,
		FlushInterval: 60 * time.Second,
	})

	// Add collectors based on configuration
	if err := setupCollectors(manager, config); err != nil {
		logger.WithError(err).Fatal("Failed to setup collectors")
	}

	// Start collector manager
	if err := manager.Start(); err != nil {
		logger.WithError(err).Fatal("Failed to start collector manager")
	}

	// Start HTTP server for health checks and metrics
	go startHTTPServer(config.Port, manager)

	// Wait for shutdown signal
	logger.Info("Market Data Service started successfully")
	waitForShutdown(manager)
}

// Config holds application configuration
type Config struct {
	Port           string
	RedisURL       string
	DatabaseURL    string

	// QuestDB
	QuestDBEnabled bool
	QuestDBHost    string
	QuestDBPort    int

	// Capital.com
	CapitalEnabled bool
	CapitalCST     string
	CapitalToken   string
	CapitalSymbols []string

	// Alpha Vantage (keeping as backup)
	AlphaEnabled      bool
	AlphaAPIKey       string
	AlphaSymbols      []string
	AlphaRateLimit    int

	// Binance
	BinanceEnabled bool
	BinanceSymbols []string

	// Alpaca (FREE real-time WebSocket)
	AlpacaEnabled   bool
	AlpacaAPIKey    string
	AlpacaAPISecret string
	AlpacaSymbols   []string

	// Twelve Data (800 calls/day, 99.95% uptime)
	TwelveEnabled bool
	TwelveAPIKey  string
	TwelveSymbols []string

	// Finnhub (60 calls/min)
	FinnhubEnabled    bool
	FinnhubAPIKey     string
	FinnhubSymbols    []string
	FinnhubRateLimit  int
}

// loadConfig loads configuration from environment variables
func loadConfig() *Config {
	return &Config{
		Port:        getEnv("PORT", "8003"),
		RedisURL:    getEnv("REDIS_URL", "redis://localhost:6379/0"),
		DatabaseURL: getEnv("DATABASE_URL", ""),

		// QuestDB
		QuestDBEnabled: getEnvBool("QUESTDB_ENABLED", true),
		QuestDBHost:    getEnv("QUESTDB_HOST", "questdb"),
		QuestDBPort:    getEnvInt("QUESTDB_PORT", 9009),

		// Capital.com
		CapitalEnabled: getEnvBool("CAPITAL_ENABLED", true),
		CapitalCST:     getEnv("CAPITAL_CST", ""),
		CapitalToken:   getEnv("CAPITAL_SECURITY_TOKEN", ""),
		CapitalSymbols: getEnvList("CAPITAL_SYMBOLS", "BITCOIN,US500,EURUSD,GOLD"),

		// Alpha Vantage (backup only)
		AlphaEnabled:   getEnvBool("ALPHA_ENABLED", false), // Disabled by default
		AlphaAPIKey:    getEnv("ALPHA_VANTAGE_API_KEY", ""),
		AlphaSymbols:   getEnvList("ALPHA_SYMBOLS", "AAPL,TSLA,MSFT,GOOGL"),
		AlphaRateLimit: getEnvInt("ALPHA_RATE_LIMIT", 5),

		// Binance
		BinanceEnabled: getEnvBool("BINANCE_ENABLED", true),
		BinanceSymbols: getEnvList("BINANCE_SYMBOLS", "BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT"),

		// Alpaca (FREE real-time WebSocket)
		AlpacaEnabled:   getEnvBool("ALPACA_ENABLED", true),
		AlpacaAPIKey:    getEnv("ALPACA_API_KEY", ""),
		AlpacaAPISecret: getEnv("ALPACA_API_SECRET", ""),
		AlpacaSymbols:   getEnvList("ALPACA_SYMBOLS", "AAPL,TSLA,MSFT,GOOGL,AMZN,NVDA"),

		// Twelve Data (800/day, 99.95% uptime)
		TwelveEnabled: getEnvBool("TWELVE_DATA_ENABLED", true),
		TwelveAPIKey:  getEnv("TWELVE_DATA_API_KEY", ""),
		TwelveSymbols: getEnvList("TWELVE_DATA_SYMBOLS", "AAPL,TSLA,MSFT,GOOGL"),

		// Finnhub (60/min)
		FinnhubEnabled:   getEnvBool("FINNHUB_ENABLED", true),
		FinnhubAPIKey:    getEnv("FINNHUB_API_KEY", ""),
		FinnhubSymbols:   getEnvList("FINNHUB_SYMBOLS", "AAPL,TSLA,MSFT,GOOGL"),
		FinnhubRateLimit: getEnvInt("FINNHUB_RATE_LIMIT", 60),
	}
}

// setupCollectors creates and adds collectors to the manager
func setupCollectors(manager *collectors.Manager, config *Config) error {
	// Capital.com collector
	if config.CapitalEnabled {
		if config.CapitalCST == "" || config.CapitalToken == "" {
			logger.Warn("Capital.com credentials not provided, skipping Capital.com collector")
		} else {
			capitalCollector := collectors.NewCapitalCollector(
				config.CapitalCST,
				config.CapitalToken,
				config.CapitalSymbols,
			)
			if err := manager.AddCollector(capitalCollector); err != nil {
				return fmt.Errorf("failed to add Capital.com collector: %w", err)
			}
			logger.WithField("symbols", config.CapitalSymbols).Info("Capital.com collector configured")
		}
	}

	// Alpha Vantage collector
	if config.AlphaEnabled {
		if config.AlphaAPIKey == "" {
			logger.Warn("Alpha Vantage API key not provided, skipping Alpha Vantage collector")
		} else {
			alphaCollector := collectors.NewAlphaVantageCollector(
				config.AlphaAPIKey,
				config.AlphaSymbols,
				config.AlphaRateLimit,
			)
			if err := manager.AddCollector(alphaCollector); err != nil {
				return fmt.Errorf("failed to add Alpha Vantage collector: %w", err)
			}
			logger.WithField("symbols", config.AlphaSymbols).Info("Alpha Vantage collector configured")
		}
	}

	// Binance collector
	if config.BinanceEnabled {
		binanceCollector := collectors.NewBinanceCollector(config.BinanceSymbols)
		if err := manager.AddCollector(binanceCollector); err != nil {
			return fmt.Errorf("failed to add Binance collector: %w", err)
		}
		logger.WithField("symbols", config.BinanceSymbols).Info("Binance collector configured")
	}

	// Alpaca collector (FREE real-time WebSocket)
	if config.AlpacaEnabled {
		if config.AlpacaAPIKey == "" || config.AlpacaAPISecret == "" {
			logger.Warn("Alpaca credentials not provided, skipping Alpaca collector")
		} else {
			alpacaCollector := collectors.NewAlpacaCollector(
				config.AlpacaAPIKey,
				config.AlpacaAPISecret,
				config.AlpacaSymbols,
			)
			if err := manager.AddCollector(alpacaCollector); err != nil {
				return fmt.Errorf("failed to add Alpaca collector: %w", err)
			}
			logger.WithField("symbols", config.AlpacaSymbols).Info("Alpaca collector configured (FREE real-time)")
		}
	}

	// Twelve Data collector (800/day, 99.95% uptime)
	if config.TwelveEnabled {
		if config.TwelveAPIKey == "" {
			logger.Warn("Twelve Data API key not provided, skipping Twelve Data collector")
		} else {
			twelveCollector := collectors.NewTwelveDataCollector(
				config.TwelveAPIKey,
				config.TwelveSymbols,
			)
			if err := manager.AddCollector(twelveCollector); err != nil {
				return fmt.Errorf("failed to add Twelve Data collector: %w", err)
			}
			logger.WithField("symbols", config.TwelveSymbols).Info("Twelve Data collector configured (800/day)")
		}
	}

	// Finnhub collector (60/min rate limits)
	if config.FinnhubEnabled {
		if config.FinnhubAPIKey == "" {
			logger.Warn("Finnhub API key not provided, skipping Finnhub collector")
		} else {
			finnhubCollector := collectors.NewFinnhubCollector(
				config.FinnhubAPIKey,
				config.FinnhubSymbols,
				config.FinnhubRateLimit,
			)
			if err := manager.AddCollector(finnhubCollector); err != nil {
				return fmt.Errorf("failed to add Finnhub collector: %w", err)
			}
			logger.WithField("symbols", config.FinnhubSymbols).Info("Finnhub collector configured (60/min)")
		}
	}

	return nil
}

// startHTTPServer starts HTTP server for health checks and metrics
func startHTTPServer(port string, manager *collectors.Manager) {
	mux := http.NewServeMux()

	// Health check endpoint
	mux.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		w.Write([]byte(`{"status":"healthy"}`))
	})

	// Stats endpoint
	mux.HandleFunc("/stats", func(w http.ResponseWriter, r *http.Request) {
		stats := manager.GetStats()
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)

		// Simple JSON formatting
		w.Write([]byte("{"))
		first := true
		for name, stat := range stats {
			if !first {
				w.Write([]byte(","))
			}
			first = false
			w.Write([]byte(fmt.Sprintf(`"%s":{"status":"%s","messages_received":%d,"messages_error":%d,"uptime":"%s"}`,
				name, stat.Status, stat.MessagesRecv, stat.MessagesErr, stat.Uptime)))
		}
		w.Write([]byte("}"))
	})

	// Prometheus metrics endpoint
	mux.Handle("/metrics", promhttp.Handler())

	// Start server
	addr := fmt.Sprintf(":%s", port)
	logger.WithField("port", port).Info("Starting HTTP server")

	server := &http.Server{
		Addr:         addr,
		Handler:      mux,
		ReadTimeout:  10 * time.Second,
		WriteTimeout: 10 * time.Second,
	}

	if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		logger.WithError(err).Fatal("HTTP server failed")
	}
}

// waitForShutdown waits for interrupt signal and gracefully shuts down
func waitForShutdown(manager *collectors.Manager) {
	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)

	<-sigChan
	logger.Info("Shutdown signal received, stopping gracefully...")

	// Create shutdown context with timeout
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()

	// Stop collector manager
	if err := manager.Stop(); err != nil {
		logger.WithError(err).Error("Error stopping collector manager")
	}

	// Wait for context or timeout
	<-ctx.Done()
	logger.Info("Market Data Service stopped")
}

// Helper functions for environment variables

func getEnv(key, defaultValue string) string {
	value := os.Getenv(key)
	if value == "" {
		return defaultValue
	}
	return value
}

func getEnvBool(key string, defaultValue bool) bool {
	value := os.Getenv(key)
	if value == "" {
		return defaultValue
	}
	return value == "true" || value == "1"
}

func getEnvInt(key string, defaultValue int) int {
	value := os.Getenv(key)
	if value == "" {
		return defaultValue
	}
	var intValue int
	fmt.Sscanf(value, "%d", &intValue)
	return intValue
}

func getEnvList(key, defaultValue string) []string {
	value := os.Getenv(key)
	if value == "" {
		value = defaultValue
	}
	// Split by comma and trim spaces
	items := strings.Split(value, ",")
	result := make([]string, 0, len(items))
	for _, item := range items {
		trimmed := strings.TrimSpace(item)
		if trimmed != "" {
			result = append(result, trimmed)
		}
	}
	return result
}
