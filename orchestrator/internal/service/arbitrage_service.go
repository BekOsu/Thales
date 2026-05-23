package service

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"

	"thales/orchestrator/internal/models"
)

// ArbitrageService handles arbitrage opportunity queries
type ArbitrageService struct {
	redisClient *redis.Client
}

// NewArbitrageService creates a new arbitrage service
func NewArbitrageService(redisURL string) *ArbitrageService {
	opt, err := redis.ParseURL(redisURL)
	if err != nil {
		panic(fmt.Sprintf("Invalid Redis URL: %v", err))
	}

	client := redis.NewClient(opt)

	return &ArbitrageService{
		redisClient: client,
	}
}

// GetActiveOpportunities retrieves current arbitrage opportunities
func (as *ArbitrageService) GetActiveOpportunities(ctx context.Context, limit int) ([]*models.ArbitrageOpportunity, error) {
	// Subscribe to Redis channel for opportunities
	// Channel: "arbitrage:opportunities"

	// For now, return mock data
	// TODO: Implement Redis pub/sub

	opportunities := []*models.ArbitrageOpportunity{
		{
			ID:              "arb_1",
			Symbol:          "BTC/USDT",
			BuyExchange:     "binance",
			SellExchange:    "coinbase",
			BuyPrice:        43250.50,
			SellPrice:       43360.25,
			SpreadPercent:   0.25,
			ProfitAfterFees: 0.05, // 0.05% after 0.2% fees
			DetectedAt:      time.Now().Add(-5 * time.Second),
			ExpiresAt:       time.Now().Add(55 * time.Second),
		},
		{
			ID:              "arb_2",
			Symbol:          "ETH/USDT",
			BuyExchange:     "kraken",
			SellExchange:    "bybit",
			BuyPrice:        2250.75,
			SellPrice:       2258.90,
			SpreadPercent:   0.36,
			ProfitAfterFees: 0.16,
			DetectedAt:      time.Now().Add(-10 * time.Second),
			ExpiresAt:       time.Now().Add(50 * time.Second),
		},
	}

	return opportunities, nil
}

// StreamOpportunities creates a real-time stream of opportunities
func (as *ArbitrageService) StreamOpportunities(ctx context.Context) (<-chan *models.ArbitrageOpportunity, error) {
	oppChan := make(chan *models.ArbitrageOpportunity, 10)

	// Subscribe to Redis pub/sub
	pubsub := as.redisClient.Subscribe(ctx, "arbitrage:opportunities")

	go func() {
		defer close(oppChan)
		defer pubsub.Close()

		for {
			select {
			case <-ctx.Done():
				return
			case msg := <-pubsub.Channel():
				var opp models.ArbitrageOpportunity
				if err := json.Unmarshal([]byte(msg.Payload), &opp); err != nil {
					continue
				}
				oppChan <- &opp
			}
		}
	}()

	return oppChan, nil
}

// Close closes the Redis connection
func (as *ArbitrageService) Close() error {
	return as.redisClient.Close()
}
