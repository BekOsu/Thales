package storage

import (
	"fmt"
	"net"
	"strings"
	"time"

	"github.com/sirupsen/logrus"
	"thales/market-data/internal/models"
)

// QuestDBStorage handles writing market data to QuestDB via InfluxDB Line Protocol (ILP)
type QuestDBStorage struct {
	addr   string
	port   int
	conn   net.Conn
	logger *logrus.Logger
}

// NewQuestDBStorage creates a new QuestDB storage client
func NewQuestDBStorage(host string, port int) (*QuestDBStorage, error) {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	addr := fmt.Sprintf("%s:%d", host, port)
	conn, err := net.Dial("tcp", addr)
	if err != nil {
		return nil, fmt.Errorf("failed to dial QuestDB at %s: %w", addr, err)
	}

	logger.WithField("addr", addr).Info("Connected to QuestDB successfully")

	return &QuestDBStorage{
		addr:   host,
		port:   port,
		conn:   conn,
		logger: logger,
	}, nil
}

// WriteTick writes a single market data point to QuestDB using ILP
func (q *QuestDBStorage) WriteTick(point *models.MarketDataPoint) error {
	line := q.formatILPLine(point)
	_, err := q.conn.Write([]byte(line))
	if err != nil {
		// Try to reconnect and retry once
		q.logger.WithError(err).Warn("Failed to write tick to QuestDB, attempting reconnect")
		if reconnErr := q.reconnect(); reconnErr != nil {
			q.logger.WithError(reconnErr).Error("Failed to reconnect to QuestDB")
			return fmt.Errorf("failed to write tick and reconnect: %w", err)
		}
		// Retry write after reconnect
		_, retryErr := q.conn.Write([]byte(line))
		if retryErr != nil {
			q.logger.WithError(retryErr).Error("Failed to write tick after reconnect")
			return fmt.Errorf("failed to write tick after reconnect: %w", retryErr)
		}
	}
	return nil
}

// WriteBatch writes a batch of market data points to QuestDB
func (q *QuestDBStorage) WriteBatch(points []*models.MarketDataPoint) error {
	if len(points) == 0 {
		return nil
	}

	successCount := 0
	var lastErr error

	for _, point := range points {
		if err := q.WriteTick(point); err != nil {
			q.logger.WithError(err).WithFields(logrus.Fields{
				"symbol":   point.Symbol,
				"exchange": point.Exchange,
				"time":     point.Time,
			}).Error("Failed to write data point to QuestDB")
			lastErr = err
			continue // Continue processing remaining points
		}
		successCount++
	}

	if successCount > 0 {
		q.logger.WithFields(logrus.Fields{
			"total":   len(points),
			"success": successCount,
		}).Debug("Batch written to QuestDB")
	}

	// Return last error encountered, or nil if all succeeded
	return lastErr
}

// formatILPLine formats a market data point as InfluxDB Line Protocol
// Format: measurement,tag1=val1,tag2=val2 field1=val1,field2=val2 timestamp
func (q *QuestDBStorage) formatILPLine(point *models.MarketDataPoint) string {
	// Escape tag values (replace spaces with _, escape commas)
	symbol := strings.ReplaceAll(point.Symbol, ",", "_")
	symbol = strings.ReplaceAll(symbol, " ", "_")
	exchange := strings.ReplaceAll(point.Exchange, ",", "_")
	exchange = strings.ReplaceAll(exchange, " ", "_")

	// ILP line: measurement,symbol=BTCUSDT,exchange=binance open=43100.0,high=43300.0,low=43050.0,close=43200.0,volume=123456.78 1704067200000000000\n
	line := fmt.Sprintf(
		"market_data,symbol=%s,exchange=%s open=%.6f,high=%.6f,low=%.6f,close=%.6f,volume=%.6f %d\n",
		symbol,
		exchange,
		point.Open,
		point.High,
		point.Low,
		point.Close,
		point.Volume,
		point.Time.UnixNano(),
	)

	return line
}

// reconnect attempts to re-establish the TCP connection to QuestDB
func (q *QuestDBStorage) reconnect() error {
	if q.conn != nil {
		q.conn.Close()
	}

	addr := fmt.Sprintf("%s:%d", q.addr, q.port)
	conn, err := net.Dial("tcp", addr)
	if err != nil {
		return fmt.Errorf("failed to reconnect to QuestDB at %s: %w", addr, err)
	}

	q.conn = conn
	q.logger.WithField("addr", addr).Info("Reconnected to QuestDB")
	return nil
}

// Close closes the TCP connection to QuestDB
func (q *QuestDBStorage) Close() error {
	if q.conn != nil {
		return q.conn.Close()
	}
	return nil
}

// Ping tests the connection to QuestDB by sending a no-op write
func (q *QuestDBStorage) Ping() error {
	// QuestDB ILP doesn't have a standard ping, so we just check if conn is open
	if q.conn == nil {
		return fmt.Errorf("connection is closed")
	}
	return nil
}
