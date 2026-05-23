package cache

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"
	"github.com/sirupsen/logrus"
	"thales/market-data/internal/models"
)

const (
	priceCacheTTL     = 10 * time.Second // Cache prices for 10 seconds
	priceKeyPrefix    = "price:"
	symbolListKey     = "symbols:active"
)

// RedisCache handles caching of real-time price data
type RedisCache struct {
	client *redis.Client
	logger *logrus.Logger
	ctx    context.Context
}

// NewRedisCache creates a new Redis cache client
func NewRedisCache(redisURL string) (*RedisCache, error) {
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

	return &RedisCache{
		client: client,
		logger: logger,
		ctx:    ctx,
	}, nil
}

// SetPrice caches the latest price for a symbol
func (r *RedisCache) SetPrice(tick *models.TickData) error {
	key := r.priceKey(tick.Symbol, tick.Exchange)

	// Serialize tick data
	data, err := json.Marshal(tick)
	if err != nil {
		return fmt.Errorf("failed to marshal tick data: %w", err)
	}

	// Set with TTL
	if err := r.client.Set(r.ctx, key, data, priceCacheTTL).Err(); err != nil {
		return fmt.Errorf("failed to set price in cache: %w", err)
	}

	// Add symbol to active symbols set
	symbolKey := fmt.Sprintf("%s:%s", tick.Exchange, tick.Symbol)
	if err := r.client.SAdd(r.ctx, symbolListKey, symbolKey).Err(); err != nil {
		r.logger.WithError(err).Warn("Failed to add symbol to active list")
	}

	r.logger.WithFields(logrus.Fields{
		"symbol":   tick.Symbol,
		"exchange": tick.Exchange,
		"price":    tick.Price,
	}).Debug("Price cached")

	return nil
}

// GetPrice retrieves the latest cached price for a symbol
func (r *RedisCache) GetPrice(symbol, exchange string) (*models.TickData, error) {
	key := r.priceKey(symbol, exchange)

	data, err := r.client.Get(r.ctx, key).Bytes()
	if err == redis.Nil {
		return nil, fmt.Errorf("price not found in cache")
	} else if err != nil {
		return nil, fmt.Errorf("failed to get price from cache: %w", err)
	}

	var tick models.TickData
	if err := json.Unmarshal(data, &tick); err != nil {
		return nil, fmt.Errorf("failed to unmarshal tick data: %w", err)
	}

	return &tick, nil
}

// GetPrices retrieves prices for multiple symbols
func (r *RedisCache) GetPrices(symbols []string, exchange string) ([]*models.TickData, error) {
	keys := make([]string, len(symbols))
	for i, symbol := range symbols {
		keys[i] = r.priceKey(symbol, exchange)
	}

	// Use pipeline for efficiency
	pipe := r.client.Pipeline()
	cmds := make([]*redis.StringCmd, len(keys))

	for i, key := range keys {
		cmds[i] = pipe.Get(r.ctx, key)
	}

	_, err := pipe.Exec(r.ctx)
	if err != nil && err != redis.Nil {
		return nil, fmt.Errorf("failed to execute pipeline: %w", err)
	}

	ticks := make([]*models.TickData, 0, len(symbols))
	for _, cmd := range cmds {
		data, err := cmd.Bytes()
		if err == redis.Nil {
			continue // Skip missing prices
		} else if err != nil {
			r.logger.WithError(err).Warn("Failed to get price from pipeline result")
			continue
		}

		var tick models.TickData
		if err := json.Unmarshal(data, &tick); err != nil {
			r.logger.WithError(err).Warn("Failed to unmarshal tick data")
			continue
		}

		ticks = append(ticks, &tick)
	}

	return ticks, nil
}

// GetActiveSymbols returns all symbols that have recent price data
func (r *RedisCache) GetActiveSymbols() ([]string, error) {
	symbols, err := r.client.SMembers(r.ctx, symbolListKey).Result()
	if err != nil {
		return nil, fmt.Errorf("failed to get active symbols: %w", err)
	}
	return symbols, nil
}

// PublishPrice publishes price update to Redis pub/sub (for real-time streaming)
func (r *RedisCache) PublishPrice(tick *models.TickData) error {
	channel := fmt.Sprintf("prices:%s:%s", tick.Exchange, tick.Symbol)

	data, err := json.Marshal(tick)
	if err != nil {
		return fmt.Errorf("failed to marshal tick data: %w", err)
	}

	if err := r.client.Publish(r.ctx, channel, data).Err(); err != nil {
		return fmt.Errorf("failed to publish price: %w", err)
	}

	r.logger.WithFields(logrus.Fields{
		"channel": channel,
		"symbol":  tick.Symbol,
		"price":   tick.Price,
	}).Debug("Price published to pub/sub")

	return nil
}

// SubscribePrices subscribes to price updates for symbols
func (r *RedisCache) SubscribePrices(symbols []string, exchange string) (*redis.PubSub, error) {
	channels := make([]string, len(symbols))
	for i, symbol := range symbols {
		channels[i] = fmt.Sprintf("prices:%s:%s", exchange, symbol)
	}

	pubsub := r.client.Subscribe(r.ctx, channels...)

	// Wait for confirmation
	_, err := pubsub.Receive(r.ctx)
	if err != nil {
		return nil, fmt.Errorf("failed to subscribe: %w", err)
	}

	r.logger.WithField("channels", channels).Info("Subscribed to price channels")

	return pubsub, nil
}

// SetMarketStatus caches market status (open/closed)
func (r *RedisCache) SetMarketStatus(exchange string, isOpen bool) error {
	key := fmt.Sprintf("market:status:%s", exchange)
	status := "closed"
	if isOpen {
		status = "open"
	}

	if err := r.client.Set(r.ctx, key, status, 60*time.Second).Err(); err != nil {
		return fmt.Errorf("failed to set market status: %w", err)
	}

	return nil
}

// GetMarketStatus retrieves market status
func (r *RedisCache) GetMarketStatus(exchange string) (bool, error) {
	key := fmt.Sprintf("market:status:%s", exchange)

	status, err := r.client.Get(r.ctx, key).Result()
	if err == redis.Nil {
		return false, nil // Default to closed if not set
	} else if err != nil {
		return false, fmt.Errorf("failed to get market status: %w", err)
	}

	return status == "open", nil
}

// priceKey generates Redis key for a symbol price
func (r *RedisCache) priceKey(symbol, exchange string) string {
	return fmt.Sprintf("%s%s:%s", priceKeyPrefix, exchange, symbol)
}

// Close closes the Redis connection
func (r *RedisCache) Close() error {
	return r.client.Close()
}

// Ping tests the Redis connection
func (r *RedisCache) Ping() error {
	return r.client.Ping(r.ctx).Err()
}

// FlushPrices removes all cached prices (for testing/maintenance)
func (r *RedisCache) FlushPrices() error {
	iter := r.client.Scan(r.ctx, 0, priceKeyPrefix+"*", 0).Iterator()
	for iter.Next(r.ctx) {
		if err := r.client.Del(r.ctx, iter.Val()).Err(); err != nil {
			r.logger.WithError(err).Warn("Failed to delete price key")
		}
	}
	if err := iter.Err(); err != nil {
		return fmt.Errorf("failed to scan price keys: %w", err)
	}

	r.logger.Info("Flushed all price caches")
	return nil
}
