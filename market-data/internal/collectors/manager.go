package collectors

import (
	"context"
	"fmt"
	"sync"
	"time"

	"github.com/sirupsen/logrus"
	"thales/market-data/internal/cache"
	"thales/market-data/internal/models"
	"thales/market-data/internal/storage"
)

// Manager manages multiple data collectors
type Manager struct {
	collectors     map[string]Collector
	cache          *cache.RedisCache
	storage        *storage.TimescaleStorage
	questdb        *storage.QuestDBStorage
	logger         *logrus.Logger
	ctx            context.Context
	cancel         context.CancelFunc
	wg             sync.WaitGroup
	aggregateChan  chan *models.TickData
	batchBuffer    []*models.MarketDataPoint
	bufferMu       sync.Mutex
	batchSize      int
	flushInterval  time.Duration
}

// ManagerConfig holds configuration for the collector manager
type ManagerConfig struct {
	Cache         *cache.RedisCache
	Storage       *storage.TimescaleStorage
	QuestDB       *storage.QuestDBStorage
	BatchSize     int
	FlushInterval time.Duration
}

// NewManager creates a new collector manager
func NewManager(config *ManagerConfig) *Manager {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	ctx, cancel := context.WithCancel(context.Background())

	if config.BatchSize == 0 {
		config.BatchSize = 100 // Default batch size
	}
	if config.FlushInterval == 0 {
		config.FlushInterval = 60 * time.Second // Default 1 minute
	}

	return &Manager{
		collectors:    make(map[string]Collector),
		cache:         config.Cache,
		storage:       config.Storage,
		questdb:       config.QuestDB,
		logger:        logger,
		ctx:           ctx,
		cancel:        cancel,
		aggregateChan: make(chan *models.TickData, 10000),
		batchBuffer:   make([]*models.MarketDataPoint, 0, config.BatchSize),
		batchSize:     config.BatchSize,
		flushInterval: config.FlushInterval,
	}
}

// AddCollector adds a collector to the manager
func (m *Manager) AddCollector(collector Collector) error {
	name := collector.Name()
	if _, exists := m.collectors[name]; exists {
		return fmt.Errorf("collector %s already exists", name)
	}

	m.collectors[name] = collector
	m.logger.WithField("collector", name).Info("Collector added")
	return nil
}

// RemoveCollector removes a collector from the manager
func (m *Manager) RemoveCollector(name string) error {
	collector, exists := m.collectors[name]
	if !exists {
		return fmt.Errorf("collector %s not found", name)
	}

	if err := collector.Stop(); err != nil {
		m.logger.WithError(err).WithField("collector", name).Error("Failed to stop collector")
	}

	delete(m.collectors, name)
	m.logger.WithField("collector", name).Info("Collector removed")
	return nil
}

// Start starts all collectors and data processing
func (m *Manager) Start() error {
	m.logger.Info("Starting collector manager")

	// Start all collectors
	for name, collector := range m.collectors {
		m.wg.Add(1)
		go func(n string, c Collector) {
			defer m.wg.Done()

			if err := c.Start(m.ctx); err != nil {
				m.logger.WithError(err).WithField("collector", n).Error("Collector failed to start")
				return
			}

			// Listen to collector's data channel
			m.wg.Add(1)
			go func() {
				defer m.wg.Done()
				m.listenToCollector(c)
			}()
		}(name, collector)
	}

	// Start data aggregator
	m.wg.Add(1)
	go m.aggregateData()

	// Start batch flusher
	m.wg.Add(1)
	go m.flushBatchPeriodically()

	m.logger.Info("Collector manager started successfully")
	return nil
}

// listenToCollector listens to a collector's data channel and forwards to aggregate channel
func (m *Manager) listenToCollector(collector Collector) {
	m.logger.WithField("collector", collector.Name()).Debug("Started listening to collector")

	for {
		select {
		case <-m.ctx.Done():
			return
		case tick, ok := <-collector.GetChannel():
			if !ok {
				m.logger.WithField("collector", collector.Name()).Warn("Collector channel closed")
				return
			}
			// Forward to aggregate channel
			m.aggregateChan <- tick
		}
	}
}

// aggregateData processes incoming tick data
func (m *Manager) aggregateData() {
	defer m.wg.Done()

	m.logger.Info("Started data aggregator")

	for {
		select {
		case <-m.ctx.Done():
			m.logger.Info("Data aggregator stopping")
			return
		case tick := <-m.aggregateChan:
			m.processTick(tick)
		}
	}
}

// processTick processes a single tick
func (m *Manager) processTick(tick *models.TickData) {
	// 1. Update Redis cache (latest price) + publish to pub/sub for arbitrage scanner
	if m.cache != nil {
		if err := m.cache.SetPrice(tick); err != nil {
			m.logger.WithError(err).Error("Failed to cache price")
		}
		if err := m.cache.PublishPrice(tick); err != nil {
			m.logger.WithError(err).Debug("Failed to publish price to pub/sub")
		}
	}

	// 2. Add to batch buffer for database
	m.addToBatch(tick)

	// 3. Log for monitoring
	m.logger.WithFields(logrus.Fields{
		"symbol":   tick.Symbol,
		"exchange": tick.Exchange,
		"price":    tick.Price,
	}).Debug("Tick processed")
}

// addToBatch adds tick to batch buffer
func (m *Manager) addToBatch(tick *models.TickData) {
	m.bufferMu.Lock()
	defer m.bufferMu.Unlock()

	// Convert tick to market data point (1-minute candle)
	// For simplicity, we're using tick price for all OHLC values
	// In production, you'd aggregate ticks into proper candles
	dataPoint := &models.MarketDataPoint{
		Time:     tick.Timestamp.Truncate(time.Minute), // Round to minute
		Symbol:   tick.Symbol,
		Exchange: tick.Exchange,
		Open:     tick.Price,
		High:     tick.Price,
		Low:      tick.Price,
		Close:    tick.Price,
		Volume:   tick.Volume,
	}

	m.batchBuffer = append(m.batchBuffer, dataPoint)

	// Flush if batch is full
	if len(m.batchBuffer) >= m.batchSize {
		m.flushBatch()
	}
}

// flushBatch writes batch to database and QuestDB
func (m *Manager) flushBatch() {
	if len(m.batchBuffer) == 0 {
		return
	}

	m.logger.WithField("count", len(m.batchBuffer)).Debug("Flushing batch to database")

	if m.storage != nil {
		if err := m.storage.WriteBatch(m.batchBuffer); err != nil {
			m.logger.WithError(err).Error("Failed to write batch to TimescaleDB")
		} else {
			m.logger.WithField("count", len(m.batchBuffer)).Info("Batch written to TimescaleDB successfully")
		}
	}

	// Also write to QuestDB if configured
	if m.questdb != nil {
		if err := m.questdb.WriteBatch(m.batchBuffer); err != nil {
			m.logger.WithError(err).Error("Failed to write batch to QuestDB")
			// Don't return — TimescaleDB write succeeded, just log the error
		}
	}

	// Clear buffer
	m.batchBuffer = m.batchBuffer[:0]
}

// flushBatchPeriodically flushes batch on a timer
func (m *Manager) flushBatchPeriodically() {
	defer m.wg.Done()

	ticker := time.NewTicker(m.flushInterval)
	defer ticker.Stop()

	for {
		select {
		case <-m.ctx.Done():
			// Final flush before stopping
			m.bufferMu.Lock()
			m.flushBatch()
			m.bufferMu.Unlock()
			return
		case <-ticker.C:
			m.bufferMu.Lock()
			m.flushBatch()
			m.bufferMu.Unlock()
		}
	}
}

// Stop gracefully stops all collectors and data processing
func (m *Manager) Stop() error {
	m.logger.Info("Stopping collector manager")

	// Cancel context to signal all goroutines
	m.cancel()

	// Stop all collectors
	for name, collector := range m.collectors {
		m.logger.WithField("collector", name).Debug("Stopping collector")
		if err := collector.Stop(); err != nil {
			m.logger.WithError(err).WithField("collector", name).Error("Failed to stop collector")
		}
	}

	// Wait for all goroutines to finish
	m.wg.Wait()

	m.logger.Info("Collector manager stopped")
	return nil
}

// GetStats returns statistics for all collectors
func (m *Manager) GetStats() map[string]models.CollectorStats {
	stats := make(map[string]models.CollectorStats)
	for name, collector := range m.collectors {
		stats[name] = collector.GetStats()
	}
	return stats
}

// SubscribeAll subscribes all collectors to new symbols
func (m *Manager) SubscribeAll(symbols []string) error {
	for name, collector := range m.collectors {
		if err := collector.Subscribe(symbols); err != nil {
			m.logger.WithError(err).WithField("collector", name).Error("Failed to subscribe")
			return err
		}
	}
	return nil
}

// UnsubscribeAll unsubscribes all collectors from symbols
func (m *Manager) UnsubscribeAll(symbols []string) error {
	for name, collector := range m.collectors {
		if err := collector.Unsubscribe(symbols); err != nil {
			m.logger.WithError(err).WithField("collector", name).Error("Failed to unsubscribe")
			return err
		}
	}
	return nil
}
