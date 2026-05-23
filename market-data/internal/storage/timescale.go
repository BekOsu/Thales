package storage

import (
	"database/sql"
	"fmt"
	"strings"
	"time"

	_ "github.com/lib/pq"
	"github.com/sirupsen/logrus"
	"thales/market-data/internal/models"
)

// TimescaleStorage handles writing market data to TimescaleDB
type TimescaleStorage struct {
	db     *sql.DB
	logger *logrus.Logger
}

// NewTimescaleStorage creates a new TimescaleDB storage client
func NewTimescaleStorage(databaseURL string) (*TimescaleStorage, error) {
	logger := logrus.New()
	logger.SetFormatter(&logrus.JSONFormatter{})

	// Connect to database
	db, err := sql.Open("postgres", databaseURL)
	if err != nil {
		return nil, fmt.Errorf("failed to open database: %w", err)
	}

	// Configure connection pool
	db.SetMaxOpenConns(25)
	db.SetMaxIdleConns(5)
	db.SetConnMaxLifetime(5 * time.Minute)

	// Test connection
	if err := db.Ping(); err != nil {
		return nil, fmt.Errorf("failed to ping database: %w", err)
	}

	logger.Info("Connected to TimescaleDB successfully")

	return &TimescaleStorage{
		db:     db,
		logger: logger,
	}, nil
}

// WriteBatch writes a batch of market data points to the database
func (t *TimescaleStorage) WriteBatch(dataPoints []*models.MarketDataPoint) error {
	if len(dataPoints) == 0 {
		return nil
	}

	// Start transaction
	tx, err := t.db.Begin()
	if err != nil {
		return fmt.Errorf("failed to begin transaction: %w", err)
	}
	defer tx.Rollback()

	// Build INSERT statement with ON CONFLICT handling
	// This allows us to update existing candles if we receive duplicate data
	query := `
		INSERT INTO market_data (time, symbol, exchange, open, high, low, close, volume)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
		ON CONFLICT (time, symbol, exchange)
		DO UPDATE SET
			open = EXCLUDED.open,
			high = GREATEST(market_data.high, EXCLUDED.high),
			low = LEAST(market_data.low, EXCLUDED.low),
			close = EXCLUDED.close,
			volume = market_data.volume + EXCLUDED.volume
	`

	// Prepare statement
	stmt, err := tx.Prepare(query)
	if err != nil {
		return fmt.Errorf("failed to prepare statement: %w", err)
	}
	defer stmt.Close()

	// Execute batch inserts
	insertCount := 0
	for _, dp := range dataPoints {
		_, err := stmt.Exec(
			dp.Time,
			dp.Symbol,
			dp.Exchange,
			dp.Open,
			dp.High,
			dp.Low,
			dp.Close,
			dp.Volume,
		)
		if err != nil {
			t.logger.WithError(err).WithFields(logrus.Fields{
				"symbol":   dp.Symbol,
				"exchange": dp.Exchange,
				"time":     dp.Time,
			}).Error("Failed to insert data point")
			continue // Skip failed inserts
		}
		insertCount++
	}

	// Commit transaction
	if err := tx.Commit(); err != nil {
		return fmt.Errorf("failed to commit transaction: %w", err)
	}

	t.logger.WithFields(logrus.Fields{
		"total":    len(dataPoints),
		"inserted": insertCount,
	}).Info("Batch written to database")

	return nil
}

// WriteOne writes a single market data point
func (t *TimescaleStorage) WriteOne(dataPoint *models.MarketDataPoint) error {
	query := `
		INSERT INTO market_data (time, symbol, exchange, open, high, low, close, volume)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
		ON CONFLICT (time, symbol, exchange)
		DO UPDATE SET
			high = GREATEST(market_data.high, EXCLUDED.high),
			low = LEAST(market_data.low, EXCLUDED.low),
			close = EXCLUDED.close,
			volume = market_data.volume + EXCLUDED.volume
	`

	_, err := t.db.Exec(
		query,
		dataPoint.Time,
		dataPoint.Symbol,
		dataPoint.Exchange,
		dataPoint.Open,
		dataPoint.High,
		dataPoint.Low,
		dataPoint.Close,
		dataPoint.Volume,
	)

	if err != nil {
		return fmt.Errorf("failed to insert data point: %w", err)
	}

	t.logger.WithFields(logrus.Fields{
		"symbol":   dataPoint.Symbol,
		"exchange": dataPoint.Exchange,
		"time":     dataPoint.Time,
	}).Debug("Data point written")

	return nil
}

// GetLatestCandle retrieves the most recent candle for a symbol
func (t *TimescaleStorage) GetLatestCandle(symbol, exchange string) (*models.MarketDataPoint, error) {
	query := `
		SELECT time, symbol, exchange, open, high, low, close, volume
		FROM market_data
		WHERE symbol = $1 AND exchange = $2
		ORDER BY time DESC
		LIMIT 1
	`

	var dp models.MarketDataPoint
	err := t.db.QueryRow(query, symbol, exchange).Scan(
		&dp.Time,
		&dp.Symbol,
		&dp.Exchange,
		&dp.Open,
		&dp.High,
		&dp.Low,
		&dp.Close,
		&dp.Volume,
	)

	if err == sql.ErrNoRows {
		return nil, fmt.Errorf("no data found for symbol %s on %s", symbol, exchange)
	} else if err != nil {
		return nil, fmt.Errorf("failed to query latest candle: %w", err)
	}

	return &dp, nil
}

// GetCandles retrieves OHLCV candles for a time range
func (t *TimescaleStorage) GetCandles(symbol, exchange string, start, end time.Time, interval string) ([]*models.MarketDataPoint, error) {
	// Build query with time bucket for interval aggregation
	query := `
		SELECT
			time_bucket($1, time) AS bucket,
			symbol,
			exchange,
			FIRST(open, time) AS open,
			MAX(high) AS high,
			MIN(low) AS low,
			LAST(close, time) AS close,
			SUM(volume) AS volume
		FROM market_data
		WHERE symbol = $2
			AND exchange = $3
			AND time >= $4
			AND time <= $5
		GROUP BY bucket, symbol, exchange
		ORDER BY bucket ASC
	`

	rows, err := t.db.Query(query, interval, symbol, exchange, start, end)
	if err != nil {
		return nil, fmt.Errorf("failed to query candles: %w", err)
	}
	defer rows.Close()

	candles := make([]*models.MarketDataPoint, 0)
	for rows.Next() {
		var dp models.MarketDataPoint
		err := rows.Scan(
			&dp.Time,
			&dp.Symbol,
			&dp.Exchange,
			&dp.Open,
			&dp.High,
			&dp.Low,
			&dp.Close,
			&dp.Volume,
		)
		if err != nil {
			t.logger.WithError(err).Error("Failed to scan candle row")
			continue
		}
		candles = append(candles, &dp)
	}

	return candles, nil
}

// GetSymbols returns all symbols that have data in a time range
func (t *TimescaleStorage) GetSymbols(exchange string, start time.Time) ([]string, error) {
	query := `
		SELECT DISTINCT symbol
		FROM market_data
		WHERE exchange = $1 AND time >= $2
		ORDER BY symbol
	`

	rows, err := t.db.Query(query, exchange, start)
	if err != nil {
		return nil, fmt.Errorf("failed to query symbols: %w", err)
	}
	defer rows.Close()

	symbols := make([]string, 0)
	for rows.Next() {
		var symbol string
		if err := rows.Scan(&symbol); err != nil {
			continue
		}
		symbols = append(symbols, symbol)
	}

	return symbols, nil
}

// GetDataStats returns statistics about stored data
func (t *TimescaleStorage) GetDataStats() (map[string]interface{}, error) {
	stats := make(map[string]interface{})

	// Total rows
	var totalRows int64
	err := t.db.QueryRow("SELECT COUNT(*) FROM market_data").Scan(&totalRows)
	if err != nil {
		return nil, fmt.Errorf("failed to count rows: %w", err)
	}
	stats["total_rows"] = totalRows

	// Earliest and latest data
	var earliest, latest time.Time
	err = t.db.QueryRow(`
		SELECT MIN(time), MAX(time) FROM market_data
	`).Scan(&earliest, &latest)
	if err != nil && err != sql.ErrNoRows {
		return nil, fmt.Errorf("failed to get time range: %w", err)
	}
	stats["earliest_data"] = earliest
	stats["latest_data"] = latest

	// Symbol count
	var symbolCount int
	err = t.db.QueryRow("SELECT COUNT(DISTINCT symbol) FROM market_data").Scan(&symbolCount)
	if err != nil {
		return nil, fmt.Errorf("failed to count symbols: %w", err)
	}
	stats["symbol_count"] = symbolCount

	// Exchange count
	var exchangeCount int
	err = t.db.QueryRow("SELECT COUNT(DISTINCT exchange) FROM market_data").Scan(&exchangeCount)
	if err != nil {
		return nil, fmt.Errorf("failed to count exchanges: %w", err)
	}
	stats["exchange_count"] = exchangeCount

	return stats, nil
}

// DeleteOldData deletes data older than the retention period
func (t *TimescaleStorage) DeleteOldData(retentionDays int) (int64, error) {
	query := `
		DELETE FROM market_data
		WHERE time < NOW() - INTERVAL '%d days'
	`

	result, err := t.db.Exec(fmt.Sprintf(query, retentionDays))
	if err != nil {
		return 0, fmt.Errorf("failed to delete old data: %w", err)
	}

	rowsAffected, err := result.RowsAffected()
	if err != nil {
		return 0, fmt.Errorf("failed to get rows affected: %w", err)
	}

	t.logger.WithFields(logrus.Fields{
		"retention_days": retentionDays,
		"rows_deleted":   rowsAffected,
	}).Info("Old data deleted")

	return rowsAffected, nil
}

// BulkInsert performs a high-performance bulk insert using COPY
func (t *TimescaleStorage) BulkInsert(dataPoints []*models.MarketDataPoint) error {
	if len(dataPoints) == 0 {
		return nil
	}

	// Start transaction
	tx, err := t.db.Begin()
	if err != nil {
		return fmt.Errorf("failed to begin transaction: %w", err)
	}
	defer tx.Rollback()

	// Prepare COPY statement
	stmt, err := tx.Prepare(`
		COPY market_data (time, symbol, exchange, open, high, low, close, volume)
		FROM STDIN
	`)
	if err != nil {
		return fmt.Errorf("failed to prepare COPY statement: %w", err)
	}
	defer stmt.Close()

	// Build CSV data
	var csvData strings.Builder
	for _, dp := range dataPoints {
		csvData.WriteString(fmt.Sprintf(
			"%s\t%s\t%s\t%.8f\t%.8f\t%.8f\t%.8f\t%.8f\n",
			dp.Time.Format(time.RFC3339),
			dp.Symbol,
			dp.Exchange,
			dp.Open,
			dp.High,
			dp.Low,
			dp.Close,
			dp.Volume,
		))
	}

	// Execute COPY
	_, err = stmt.Exec(csvData.String())
	if err != nil {
		return fmt.Errorf("failed to execute COPY: %w", err)
	}

	// Commit transaction
	if err := tx.Commit(); err != nil {
		return fmt.Errorf("failed to commit transaction: %w", err)
	}

	t.logger.WithField("count", len(dataPoints)).Info("Bulk insert completed")

	return nil
}

// Close closes the database connection
func (t *TimescaleStorage) Close() error {
	return t.db.Close()
}

// Ping tests the database connection
func (t *TimescaleStorage) Ping() error {
	return t.db.Ping()
}
