package service

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"github.com/redis/go-redis/v9"
)

type MarketCache struct {
	redisClient *redis.Client
}

type RedisMarketData struct {
	Symbol    string    `json:"symbol"`
	Exchange  string    `json:"exchange"`
	Price     float64   `json:"price"`
	Volume    float64   `json:"volume"`
	Timestamp string    `json:"timestamp"`
}

func NewMarketCache(redisURL string) (*MarketCache, error) {
	opt, err := redis.ParseURL(redisURL)
	if err != nil {
		return nil, fmt.Errorf("invalid Redis URL: %w", err)
	}

	client := redis.NewClient(opt)

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	if err := client.Ping(ctx).Err(); err != nil {
		return nil, fmt.Errorf("failed to connect to Redis: %w", err)
	}

	return &MarketCache{
		redisClient: client,
	}, nil
}

func (m *MarketCache) GetPrice(symbol string) (price float64, volume float64, ts time.Time, err error) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	// Normalize: BTC-USDT → BTCUSDT, btcusdt → BTCUSDT
	normalized := strings.ToUpper(strings.ReplaceAll(symbol, "-", ""))

	exchanges := []string{"binance", "finnhub", "alphavantage"}
	var data *RedisMarketData

	for _, exchange := range exchanges {
		key := fmt.Sprintf("price:%s:%s", exchange, normalized)
		val, err := m.redisClient.Get(ctx, key).Result()

		if err == redis.Nil {
			continue
		}
		if err != nil {
			return 0, 0, time.Time{}, fmt.Errorf("redis error for key %s: %w", key, err)
		}

		data = &RedisMarketData{}
		if err := json.Unmarshal([]byte(val), data); err != nil {
			return 0, 0, time.Time{}, fmt.Errorf("failed to unmarshal market data from %s: %w", key, err)
		}

		ts, err := time.Parse(time.RFC3339, data.Timestamp)
		if err != nil {
			return 0, 0, time.Time{}, fmt.Errorf("invalid timestamp in market data: %w", err)
		}

		return data.Price, data.Volume, ts, nil
	}

	return 0, 0, time.Time{}, fmt.Errorf("price not found in Redis for symbol %s", symbol)
}

func (m *MarketCache) Close() error {
	return m.redisClient.Close()
}
