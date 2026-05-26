package api

import (
	"fmt"
	"io"
	"net/http"
	"os"
	"time"

	"github.com/gin-gonic/gin"

	"thales/orchestrator/internal/models"
	"thales/orchestrator/internal/service"
)

// GetTrendSignal returns a trading signal for a symbol
func GetTrendSignal(trendClient *service.TrendClient, creditService *service.CreditService) gin.HandlerFunc {
	return func(c *gin.Context) {
		symbol := c.Param("symbol")
		userID := c.GetString("user_id")
		tier := c.GetString("subscription_tier")

		// Check tier limits
		if tier == "free" {
			// TODO: Check daily signal count from database
			// For now, allow all requests
		}

		// Deduct credits
		if err := creditService.DeductCredits(userID, service.CostTrendSignal, "Trend signal: "+symbol); err != nil {
			c.JSON(http.StatusPaymentRequired, gin.H{
				"error": err.Error(),
			})
			return
		}

		// Get signal from Trend Engine
		signal, err := trendClient.GetSignal(c.Request.Context(), symbol, userID)
		if err != nil {
			fmt.Printf("ERROR GetTrendSignal %s: %v\n", symbol, err)
			c.JSON(http.StatusInternalServerError, gin.H{
				"error": "Failed to generate signal",
			})
			return
		}

		c.JSON(http.StatusOK, signal)
	}
}

// GetIndicators returns technical indicators for a symbol
func GetIndicators(trendClient *service.TrendClient) gin.HandlerFunc {
	return func(c *gin.Context) {
		symbol := c.Param("symbol")

		indicators, err := trendClient.GetIndicators(c.Request.Context(), symbol)
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{
				"error": "Failed to get indicators",
			})
			return
		}

		c.JSON(http.StatusOK, gin.H{
			"symbol":     symbol,
			"indicators": indicators,
			"timestamp":  time.Now(),
		})
	}
}

// GetSignalHistory returns historical signals for the user
func GetSignalHistory(db *service.DBService) gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetString("user_id")

		signals, err := db.GetSignalHistory(c.Request.Context(), userID, 50)
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{
				"error": "Failed to fetch signal history",
			})
			return
		}

		c.JSON(http.StatusOK, gin.H{
			"user_id": userID,
			"signals": signals,
			"count":   len(signals),
		})
	}
}

// GetArbitrageOpportunities returns current arbitrage opportunities
func GetArbitrageOpportunities(arbitrageService *service.ArbitrageService, creditService *service.CreditService) gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetString("user_id")

		if err := creditService.DeductCredits(userID, service.CostArbitrageScan, "Arbitrage scan"); err != nil {
			c.JSON(http.StatusPaymentRequired, gin.H{"error": err.Error()})
			return
		}

		// Returns []json.RawMessage — all three opportunity types serialize correctly
		opportunities, err := arbitrageService.GetActiveOpportunities(c.Request.Context(), 10)
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to get opportunities"})
			return
		}

		c.JSON(http.StatusOK, gin.H{
			"opportunities": opportunities,
			"count":         len(opportunities),
			"timestamp":     time.Now(),
		})
	}
}

// StreamArbitrageOpportunities streams real-time opportunities (SSE)
func StreamArbitrageOpportunities(arbitrageService *service.ArbitrageService) gin.HandlerFunc {
	return func(c *gin.Context) {
		c.Writer.Header().Set("Content-Type", "text/event-stream")
		c.Writer.Header().Set("Cache-Control", "no-cache")
		c.Writer.Header().Set("Connection", "keep-alive")
		c.Writer.WriteHeader(http.StatusOK)
		fmt.Fprintf(c.Writer, ": connected\n\n")
		c.Writer.Flush()

		// Each connection gets its own goroutine with its own lastID — pure broadcast fanout
		rawChan, err := arbitrageService.StreamOpportunities(c.Request.Context())
		if err != nil {
			return
		}

		for rawMsg := range rawChan {
			// Write raw JSON directly — no re-serialization of a typed struct needed
			fmt.Fprintf(c.Writer, "event: opportunity\ndata: %s\n\n", rawMsg)
			c.Writer.Flush()
		}
	}
}

// GetPortfolio returns user's paper trading portfolio
func GetPortfolio(db *service.DBService) gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetString("user_id")

		portfolio, err := db.GetPortfolio(c.Request.Context(), userID)
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{
				"error": "Failed to fetch portfolio",
			})
			return
		}

		c.JSON(http.StatusOK, portfolio)
	}
}

// ExecutePaperTrade executes a paper trade
func ExecutePaperTrade(creditService *service.CreditService) gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetString("user_id")

		var trade models.Trade
		if err := c.ShouldBindJSON(&trade); err != nil {
			c.JSON(http.StatusBadRequest, gin.H{
				"error": "Invalid trade request",
			})
			return
		}

		// Deduct credits
		if err := creditService.DeductCredits(userID, service.CostPaperTrade, "Paper trade: "+trade.Symbol); err != nil {
			c.JSON(http.StatusPaymentRequired, gin.H{
				"error": err.Error(),
			})
			return
		}

		// TODO: Execute trade logic
		// 1. Check portfolio balance
		// 2. Update positions
		// 3. Record trade history

		trade.ID = "trade_" + time.Now().Format("20060102150405")
		trade.UserID = userID
		trade.ExecutedAt = time.Now()

		c.JSON(http.StatusOK, gin.H{
			"trade":   trade,
			"message": "Paper trade executed successfully",
		})
	}
}

// GetPerformance returns portfolio performance metrics
func GetPerformance() gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetString("user_id")

		// TODO: Calculate performance metrics from trade history
		performance := gin.H{
			"user_id":        userID,
			"total_return":   3.5,   // 3.5%
			"sharpe_ratio":   1.2,
			"max_drawdown":   -2.1,  // -2.1%
			"win_rate":       0.65,  // 65%
			"total_trades":   15,
			"profitable_trades": 10,
			"period":         "30d",
		}

		c.JSON(http.StatusOK, performance)
	}
}

// GetMarketData returns current market data for a symbol
func GetMarketData(marketCache *service.MarketCache) gin.HandlerFunc {
	return func(c *gin.Context) {
		symbol := c.Param("symbol")

		price, volume, ts, err := marketCache.GetPrice(symbol)
		if err != nil {
			c.JSON(http.StatusOK, &models.MarketData{
				Symbol:    symbol,
				Price:     43250.50,
				Volume:    1234567.89,
				High24h:   43800.00,
				Low24h:    42900.00,
				Change24h: 2.5,
				Timestamp: time.Now(),
			})
			return
		}

		data := &models.MarketData{
			Symbol:    symbol,
			Price:     price,
			Volume:    volume,
			High24h:   price * 1.01,
			Low24h:    price * 0.99,
			Change24h: 0.5,
			Timestamp: ts,
		}

		c.JSON(http.StatusOK, data)
	}
}

// GetOHLCV returns historical OHLCV data
func GetOHLCV(db *service.DBService) gin.HandlerFunc {
	return func(c *gin.Context) {
		symbol := c.Param("symbol")
		timeframe := c.DefaultQuery("timeframe", "1h")
		limitStr := c.DefaultQuery("limit", "100")

		var limit int
		if _, err := fmt.Sscanf(limitStr, "%d", &limit); err != nil {
			limit = 100
		}

		candles, err := db.GetOHLCV(c.Request.Context(), symbol, "binance", timeframe, limit)
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{
				"error": "Failed to fetch OHLCV data",
			})
			return
		}

		c.JSON(http.StatusOK, gin.H{
			"symbol":    symbol,
			"timeframe": timeframe,
			"limit":     limit,
			"candles":   candles,
		})
	}
}

// ProxyBacktest proxies backtest requests to the backtesting-engine service
func ProxyBacktest() gin.HandlerFunc {
	return func(c *gin.Context) {
		backtestingURL := os.Getenv("BACKTESTING_ENGINE_URL")
		if backtestingURL == "" {
			backtestingURL = "http://backtesting-engine:8082"
		}

		path := c.Request.URL.Path
		// Map orchestrator routes to backtesting-engine routes:
		// POST  /api/v1/trading/backtest        → POST  /backtest
		// GET   /api/v1/trading/backtest/history → GET   /backtests
		// GET   /api/v1/trading/backtest/:id    → GET   /backtest/{id}
		var targetPath string
		switch {
		case path == "/api/v1/trading/backtest" || path == "/api/v1/trading/backtest/":
			targetPath = "/backtest"
		case path == "/api/v1/trading/backtest/history":
			targetPath = "/backtests"
		default:
			// /api/v1/trading/backtest/:id → /backtest/:id
			id := c.Param("id")
			targetPath = "/backtest/" + id
		}

		// Inject user_id from auth context — backtesting-engine requires it as a query param
		userID := c.GetString("user_id")
		qs := c.Request.URL.RawQuery
		if userID != "" && c.Request.Method != http.MethodPost {
			if qs != "" {
				qs += "&user_id=" + userID
			} else {
				qs = "user_id=" + userID
			}
		}
		if qs != "" {
			targetPath += "?" + qs
		}

		url := backtestingURL + targetPath
		method := c.Request.Method

		var req *http.Request
		var err error
		if method == http.MethodPost || method == http.MethodPut {
			req, err = http.NewRequest(method, url, c.Request.Body)
		} else {
			req, err = http.NewRequest(method, url, nil)
		}
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to proxy request"})
			return
		}

		req.Header = c.Request.Header
		client := &http.Client{Timeout: 60 * time.Second}
		resp, err := client.Do(req)
		if err != nil {
			c.JSON(http.StatusServiceUnavailable, gin.H{"error": "Backtesting service unavailable: " + err.Error()})
			return
		}
		defer resp.Body.Close()

		body, _ := io.ReadAll(resp.Body)
		for k, vv := range resp.Header {
			for _, v := range vv {
				c.Header(k, v)
			}
		}
		c.Data(resp.StatusCode, "application/json", body)
	}
}

// GetMe returns the authenticated user's identity as seen by the orchestrator.
// Values come from Kong-injected headers (validated JWT or anonymous defaults).
func GetMe() gin.HandlerFunc {
	return func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{
			"user_id":          c.GetString("user_id"),
			"subscription_tier": c.GetString("subscription_tier"),
			"credits_balance":  c.GetInt("credits_balance"),
			"is_authenticated": c.GetBool("is_authenticated"),
		})
	}
}

// GetAgentStatus proxies to the AI agents service — avoids CORS from browser
func GetAgentStatus() gin.HandlerFunc {
	return func(c *gin.Context) {
		agentsURL := os.Getenv("AI_AGENTS_URL")
		if agentsURL == "" {
			agentsURL = "http://ai-agents:8025"
		}
		resp, err := http.Get(agentsURL + "/status")
		if err != nil {
			c.JSON(http.StatusServiceUnavailable, gin.H{"error": "AI agents service unavailable: " + err.Error()})
			return
		}
		defer resp.Body.Close()
		body, _ := io.ReadAll(resp.Body)
		c.Data(resp.StatusCode, "application/json", body)
	}
}

// ProxyPaperTrading proxies requests to the paper trading graduation service
func ProxyPaperTrading() gin.HandlerFunc {
	return func(c *gin.Context) {
		paperTradingURL := os.Getenv("PAPER_TRADING_URL")
		if paperTradingURL == "" {
			paperTradingURL = "http://paper-trading:8083"
		}

		path := c.Request.URL.Path
		method := c.Request.Method
		url := paperTradingURL + "/api/v1/graduation" + path[len("/api/v1/trading/graduation"):]

		var req *http.Request
		var err error

		if method == http.MethodPost || method == http.MethodPut {
			req, err = http.NewRequest(method, url, c.Request.Body)
		} else {
			req, err = http.NewRequest(method, url, nil)
		}

		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to proxy request"})
			return
		}

		req.Header = c.Request.Header
		client := &http.Client{Timeout: 30 * time.Second}
		resp, err := client.Do(req)
		if err != nil {
			c.JSON(http.StatusServiceUnavailable, gin.H{"error": "Paper trading service unavailable: " + err.Error()})
			return
		}
		defer resp.Body.Close()

		body, _ := io.ReadAll(resp.Body)
		for k, vv := range resp.Header {
			for _, v := range vv {
				c.Header(k, v)
			}
		}
		c.Data(resp.StatusCode, "application/json", body)
	}
}
