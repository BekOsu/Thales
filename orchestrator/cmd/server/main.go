package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/joho/godotenv"
	"github.com/prometheus/client_golang/prometheus/promhttp"

	"thales/orchestrator/internal/api"
	"thales/orchestrator/internal/middleware"
	"thales/orchestrator/internal/service"
)

func main() {
	// Load environment variables
	if err := godotenv.Load(); err != nil {
		log.Println("No .env file found, using environment variables")
	}

	// Initialize services
	creditService := service.NewCreditService(
		os.Getenv("CREDIT_SERVICE_URL"),
	)

	trendClient, err := service.NewTrendClient(os.Getenv("TREND_ENGINE_GRPC_URL"))
	if err != nil {
		log.Fatalf("Failed to connect to Trend Engine: %v", err)
	}
	defer trendClient.Close()

	arbitrageService := service.NewArbitrageService(
		os.Getenv("REDIS_URL"),
	)

	marketCache, err := service.NewMarketCache(
		os.Getenv("REDIS_URL"),
	)
	if err != nil {
		log.Printf("Warning: Failed to connect to Redis for market cache: %v", err)
	}

	dbService, err := service.NewDBService(
		os.Getenv("DATABASE_URL"),
	)
	if err != nil {
		log.Printf("Warning: Failed to connect to database: %v", err)
	}
	if dbService != nil {
		defer dbService.Close()
	}

	// Sync Hermes YAML
	if err := service.SyncHermesYAML(
		context.Background(),
		os.Getenv("HERMES_YAML"),
		os.Getenv("HERMES_URL"),
		os.Getenv("HERMES_API_KEY"),
	); err != nil {
		log.Printf("Warning: Hermes sync failed: %v", err)
	}

	// Initialize Gin router
	router := gin.Default()

	// Middleware
	router.Use(middleware.CORS())
	router.Use(middleware.Logger())
	router.Use(middleware.Recovery())

	// Health check
	router.GET("/health", func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{
			"status":  "healthy",
			"service": "trading-orchestrator",
			"version": "1.0.0",
		})
	})

	// Prometheus metrics
	router.GET("/metrics", gin.WrapH(promhttp.Handler()))

	// API v1 routes
	v1 := router.Group("/api/v1/trading")
	v1.Use(middleware.AuthMiddleware()) // Keycloak auth
	v1.Use(middleware.RateLimitMiddleware())
	{
		// Trend Trading endpoints — static route must come before param route
		v1.GET("/signals/history", api.GetSignalHistory(dbService))
		v1.GET("/signals/:symbol", api.GetTrendSignal(trendClient, creditService))
		v1.GET("/indicators/:symbol", api.GetIndicators(trendClient))

		// Arbitrage endpoints
		v1.GET("/arbitrage/opportunities", api.GetArbitrageOpportunities(arbitrageService, creditService))
		v1.GET("/arbitrage/active", api.StreamArbitrageOpportunities(arbitrageService))

		// Portfolio endpoints (paper trading)
		v1.GET("/portfolio", api.GetPortfolio(dbService))
		v1.POST("/portfolio/trade", api.ExecutePaperTrade(creditService))
		v1.GET("/portfolio/performance", api.GetPerformance())

		// Market data endpoints
		v1.GET("/market/:symbol", api.GetMarketData(marketCache))
		v1.GET("/market/:symbol/ohlcv", api.GetOHLCV(dbService))

		// Backtesting endpoints — static route must come before param route
		v1.POST("/backtest", api.ProxyBacktest())
		v1.GET("/backtest/history", api.ProxyBacktest())
		v1.GET("/backtest/:id", api.ProxyBacktest())

		// Current user identity (Kong-injected headers)
		v1.GET("/me", api.GetMe())

		// AI agents proxy
		v1.GET("/agents/status", api.GetAgentStatus())

		// Paper trading graduation proxy — static route before param route
		v1.GET("/graduation/leaderboard", api.ProxyPaperTrading())
		v1.GET("/graduation/:user_id", api.ProxyPaperTrading())
		v1.POST("/graduation/:user_id/evaluate", api.ProxyPaperTrading())
		v1.GET("/graduation/:user_id/badges", api.ProxyPaperTrading())
	}

	// Start server
	port := os.Getenv("PORT")
	if port == "" {
		port = "8000"
	}

	srv := &http.Server{
		Addr:    ":" + port,
		Handler: router,
	}

	// Graceful shutdown
	go func() {
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("Failed to start server: %v", err)
		}
	}()

	log.Printf("Trading Orchestrator started on port %s", port)

	// Wait for interrupt signal
	quit := make(chan os.Signal, 1)
	signal.Notify(quit, syscall.SIGINT, syscall.SIGTERM)
	<-quit

	log.Println("Shutting down server...")

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	if err := srv.Shutdown(ctx); err != nil {
		log.Fatal("Server forced to shutdown:", err)
	}

	log.Println("Server exited")
}
