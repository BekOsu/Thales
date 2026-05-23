package collectors

import (
	"context"
	"thales/market-data/internal/models"
)

// Collector is the interface that all data collectors must implement
type Collector interface {
	// Start begins collecting data
	Start(ctx context.Context) error

	// Stop gracefully stops the collector
	Stop() error

	// Name returns the collector name
	Name() string

	// GetStats returns current collector statistics
	GetStats() models.CollectorStats

	// Subscribe adds symbols to watch
	Subscribe(symbols []string) error

	// Unsubscribe removes symbols from watch
	Unsubscribe(symbols []string) error

	// GetChannel returns the channel for receiving data
	GetChannel() <-chan *models.TickData
}

// BaseCollector provides common functionality for all collectors
type BaseCollector struct {
	name          string
	enabled       bool
	symbols       []string
	stats         models.CollectorStats
	dataChan      chan *models.TickData
	stopChan      chan struct{}
	reconnectTime int
}

// NewBaseCollector creates a new base collector
func NewBaseCollector(name string, symbols []string) *BaseCollector {
	return &BaseCollector{
		name:          name,
		enabled:       true,
		symbols:       symbols,
		dataChan:      make(chan *models.TickData, 1000),
		stopChan:      make(chan struct{}),
		reconnectTime: 5, // 5 seconds
		stats: models.CollectorStats{
			CollectorName: name,
			Status:        "initialized",
		},
	}
}

// Name returns the collector name
func (b *BaseCollector) Name() string {
	return b.name
}

// GetStats returns current statistics
func (b *BaseCollector) GetStats() models.CollectorStats {
	return b.stats
}

// GetChannel returns the data channel
func (b *BaseCollector) GetChannel() <-chan *models.TickData {
	return b.dataChan
}
