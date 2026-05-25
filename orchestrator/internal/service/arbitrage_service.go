package service

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"
)

// ArbitrageService reads arbitrage opportunities from the Redis Stream written by arbitrage-scanner.
type ArbitrageService struct {
	redisClient *redis.Client
}

func NewArbitrageService(redisURL string) *ArbitrageService {
	opt, err := redis.ParseURL(redisURL)
	if err != nil {
		panic(fmt.Sprintf("Invalid Redis URL: %v", err))
	}
	return &ArbitrageService{redisClient: redis.NewClient(opt)}
}

// GetActiveOpportunities returns the most recent `limit` entries from the stream.
// Returns raw JSON so all three opportunity types (cross-exchange, triangular, funding-rate)
// serialize correctly without a shared struct.
func (as *ArbitrageService) GetActiveOpportunities(ctx context.Context, limit int) ([]json.RawMessage, error) {
	entries, err := as.redisClient.XRevRangeN(ctx, "arbitrage:stream", "+", "-", int64(limit)).Result()
	if err != nil {
		return nil, fmt.Errorf("failed to read stream: %w", err)
	}

	results := make([]json.RawMessage, 0, len(entries))
	for _, entry := range entries {
		if data, ok := entry.Values["data"].(string); ok {
			results = append(results, json.RawMessage(data))
		}
	}
	return results, nil
}

// StreamOpportunities delivers new stream entries to the caller via XREAD BLOCK.
// Each goroutine maintains its own lastID so every SSE connection receives every event
// (broadcast fanout). Consumer groups are intentionally NOT used here — those are for
// exactly-once pipelines, not broadcast.
func (as *ArbitrageService) StreamOpportunities(ctx context.Context) (<-chan json.RawMessage, error) {
	ch := make(chan json.RawMessage, 10)

	go func() {
		defer close(ch)
		lastID := "$" // start from next new entry only

		for {
			select {
			case <-ctx.Done():
				return
			default:
			}

			entries, err := as.redisClient.XRead(ctx, &redis.XReadArgs{
				Streams: []string{"arbitrage:stream", lastID},
				Count:   10,
				Block:   5 * time.Second,
			}).Result()

			if err == redis.Nil {
				// block timeout with no entries — loop
				continue
			}
			if err != nil {
				if ctx.Err() != nil {
					return
				}
				continue
			}

			for _, stream := range entries {
				for _, msg := range stream.Messages {
					lastID = msg.ID
					if data, ok := msg.Values["data"].(string); ok {
						select {
						case ch <- json.RawMessage(data):
						case <-ctx.Done():
							return
						}
					}
				}
			}
		}
	}()

	return ch, nil
}

func (as *ArbitrageService) Close() error {
	return as.redisClient.Close()
}
