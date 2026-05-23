package cache

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"
	"github.com/sirupsen/logrus"
	"thales/arbitrage-scanner/internal/models"
)

// RedisClient handles Redis operations for arbitrage scanner
type RedisClient struct {
	client *redis.Client
	logger *logrus.Logger
	ctx    context.Context
}

// NewRedisClient creates a new Redis client
func NewRedisClient(redisURL string) (*RedisClient, error) {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	// Parse Redis URL
	opts, err := redis.ParseURL(redisURL)
	if err != nil {
		return nil, fmt.Errorf("failed to parse Redis URL: %w", err)
	}

	client := redis.NewClient(opts)

	// Test connection
	ctx := context.Background()
	if err := client.Ping(ctx).Err(); err != nil {
		return nil, fmt.Errorf("failed to connect to Redis: %w", err)
	}

	logger.Info("Connected to Redis successfully")

	return &RedisClient{
		client: client,
		logger: logger,
		ctx:    ctx,
	}, nil
}

// SubscribeToPrices subscribes to price updates from market data service
func (r *RedisClient) SubscribeToPrices(exchanges []string, symbols []string, priceHandler func(*models.PriceData)) error {
	// Build channel patterns
	var channels []string
	for _, exchange := range exchanges {
		for _, symbol := range symbols {
			channel := fmt.Sprintf("prices:%s:%s", exchange, symbol)
			channels = append(channels, channel)
		}
	}

	// Subscribe to channels
	pubsub := r.client.Subscribe(r.ctx, channels...)

	// Wait for confirmation
	_, err := pubsub.Receive(r.ctx)
	if err != nil {
		return fmt.Errorf("failed to subscribe to price channels: %w", err)
	}

	r.logger.WithField("channels", len(channels)).Info("Subscribed to price updates")

	// Start listening for messages
	go func() {
		ch := pubsub.Channel()
		for msg := range ch {
			var priceData models.PriceData
			if err := json.Unmarshal([]byte(msg.Payload), &priceData); err != nil {
				r.logger.WithError(err).Error("Failed to unmarshal price data")
				continue
			}

			// Call handler
			priceHandler(&priceData)
		}
	}()

	return nil
}

// PublishOpportunity publishes an arbitrage opportunity
func (r *RedisClient) PublishOpportunity(opp *models.ArbitrageOpportunity) error {
	channel := "arbitrage:opportunities"

	data, err := json.Marshal(opp)
	if err != nil {
		return fmt.Errorf("failed to marshal opportunity: %w", err)
	}

	if err := r.client.Publish(r.ctx, channel, data).Err(); err != nil {
		return fmt.Errorf("failed to publish opportunity: %w", err)
	}

	r.logger.WithFields(logrus.Fields{
		"id":     opp.ID,
		"symbol": opp.Symbol,
		"profit": fmt.Sprintf("%.2f%%", opp.ProfitAfterFees),
	}).Debug("Opportunity published to Redis")

	return nil
}

// PublishTriangularOpportunity publishes a triangular arbitrage opportunity
func (r *RedisClient) PublishTriangularOpportunity(opp *models.TriangularOpportunity) error {
	channel := "arbitrage:triangular"

	data, err := json.Marshal(opp)
	if err != nil {
		return fmt.Errorf("failed to marshal triangular opportunity: %w", err)
	}

	if err := r.client.Publish(r.ctx, channel, data).Err(); err != nil {
		return fmt.Errorf("failed to publish triangular opportunity: %w", err)
	}

	r.logger.WithFields(logrus.Fields{
		"id":     opp.ID,
		"path":   opp.Path,
		"profit": fmt.Sprintf("%.2f%%", opp.ProfitAfterFees),
	}).Debug("Triangular opportunity published to Redis")

	return nil
}

// CacheOpportunity caches an opportunity with TTL
func (r *RedisClient) CacheOpportunity(opp *models.ArbitrageOpportunity, ttl time.Duration) error {
	key := fmt.Sprintf("opportunity:%s", opp.ID)

	data, err := json.Marshal(opp)
	if err != nil {
		return fmt.Errorf("failed to marshal opportunity: %w", err)
	}

	if err := r.client.Set(r.ctx, key, data, ttl).Err(); err != nil {
		return fmt.Errorf("failed to cache opportunity: %w", err)
	}

	return nil
}

// GetActiveOpportunities retrieves all active opportunities from cache
func (r *RedisClient) GetActiveOpportunities() ([]*models.ArbitrageOpportunity, error) {
	keys, err := r.client.Keys(r.ctx, "opportunity:*").Result()
	if err != nil {
		return nil, fmt.Errorf("failed to get opportunity keys: %w", err)
	}

	opportunities := make([]*models.ArbitrageOpportunity, 0, len(keys))

	for _, key := range keys {
		data, err := r.client.Get(r.ctx, key).Bytes()
		if err == redis.Nil {
			continue // Key expired
		} else if err != nil {
			r.logger.WithError(err).Warn("Failed to get opportunity from cache")
			continue
		}

		var opp models.ArbitrageOpportunity
		if err := json.Unmarshal(data, &opp); err != nil {
			r.logger.WithError(err).Warn("Failed to unmarshal opportunity")
			continue
		}

		opportunities = append(opportunities, &opp)
	}

	return opportunities, nil
}

// Close closes the Redis connection
func (r *RedisClient) Close() error {
	return r.client.Close()
}
