package storage

import (
	"database/sql"
	"fmt"
	"time"

	_ "github.com/lib/pq"
	"github.com/sirupsen/logrus"
	"thales/arbitrage-scanner/internal/models"
)

// TimescaleStorage handles writing arbitrage opportunities to TimescaleDB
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

// SaveOpportunity saves an arbitrage opportunity to the database
func (t *TimescaleStorage) SaveOpportunity(opp *models.ArbitrageOpportunity) error {
	query := `
		INSERT INTO arbitrage_opportunities (
			id, symbol, buy_exchange, sell_exchange, buy_price, sell_price,
			spread_percent, profit_after_fees, detected_at, expired_at, executed
		) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
		ON CONFLICT (id) DO NOTHING
	`

	_, err := t.db.Exec(
		query,
		opp.ID,
		opp.Symbol,
		opp.BuyExchange,
		opp.SellExchange,
		opp.BuyPrice,
		opp.SellPrice,
		opp.SpreadPercent,
		opp.ProfitAfterFees,
		opp.DetectedAt,
		opp.ExpiredAt,
		opp.Executed,
	)

	if err != nil {
		return fmt.Errorf("failed to save opportunity: %w", err)
	}

	t.logger.WithFields(logrus.Fields{
		"id":     opp.ID,
		"symbol": opp.Symbol,
	}).Debug("Opportunity saved to database")

	return nil
}

// GetRecentOpportunities retrieves recent arbitrage opportunities
func (t *TimescaleStorage) GetRecentOpportunities(limit int) ([]*models.ArbitrageOpportunity, error) {
	query := `
		SELECT id, symbol, buy_exchange, sell_exchange, buy_price, sell_price,
		       spread_percent, profit_after_fees, detected_at, expired_at, executed
		FROM arbitrage_opportunities
		ORDER BY detected_at DESC
		LIMIT $1
	`

	rows, err := t.db.Query(query, limit)
	if err != nil {
		return nil, fmt.Errorf("failed to query opportunities: %w", err)
	}
	defer rows.Close()

	opportunities := make([]*models.ArbitrageOpportunity, 0, limit)

	for rows.Next() {
		var opp models.ArbitrageOpportunity
		err := rows.Scan(
			&opp.ID,
			&opp.Symbol,
			&opp.BuyExchange,
			&opp.SellExchange,
			&opp.BuyPrice,
			&opp.SellPrice,
			&opp.SpreadPercent,
			&opp.ProfitAfterFees,
			&opp.DetectedAt,
			&opp.ExpiredAt,
			&opp.Executed,
		)
		if err != nil {
			t.logger.WithError(err).Error("Failed to scan opportunity row")
			continue
		}

		opportunities = append(opportunities, &opp)
	}

	return opportunities, nil
}

// GetActiveOpportunities retrieves currently active (non-expired) opportunities
func (t *TimescaleStorage) GetActiveOpportunities() ([]*models.ArbitrageOpportunity, error) {
	query := `
		SELECT id, symbol, buy_exchange, sell_exchange, buy_price, sell_price,
		       spread_percent, profit_after_fees, detected_at, expired_at, executed
		FROM arbitrage_opportunities
		WHERE (expired_at IS NULL OR expired_at > NOW())
		  AND executed = FALSE
		ORDER BY profit_after_fees DESC
		LIMIT 100
	`

	rows, err := t.db.Query(query)
	if err != nil {
		return nil, fmt.Errorf("failed to query active opportunities: %w", err)
	}
	defer rows.Close()

	opportunities := make([]*models.ArbitrageOpportunity, 0)

	for rows.Next() {
		var opp models.ArbitrageOpportunity
		err := rows.Scan(
			&opp.ID,
			&opp.Symbol,
			&opp.BuyExchange,
			&opp.SellExchange,
			&opp.BuyPrice,
			&opp.SellPrice,
			&opp.SpreadPercent,
			&opp.ProfitAfterFees,
			&opp.DetectedAt,
			&opp.ExpiredAt,
			&opp.Executed,
		)
		if err != nil {
			t.logger.WithError(err).Error("Failed to scan opportunity row")
			continue
		}

		opportunities = append(opportunities, &opp)
	}

	return opportunities, nil
}

// GetOpportunityStats returns statistics about detected opportunities
func (t *TimescaleStorage) GetOpportunityStats() (map[string]interface{}, error) {
	stats := make(map[string]interface{})

	// Total opportunities
	var total int64
	err := t.db.QueryRow("SELECT COUNT(*) FROM arbitrage_opportunities").Scan(&total)
	if err != nil {
		return nil, fmt.Errorf("failed to count opportunities: %w", err)
	}
	stats["total_opportunities"] = total

	// Active opportunities
	var active int64
	err = t.db.QueryRow(`
		SELECT COUNT(*) FROM arbitrage_opportunities
		WHERE (expired_at IS NULL OR expired_at > NOW()) AND executed = FALSE
	`).Scan(&active)
	if err != nil {
		return nil, fmt.Errorf("failed to count active opportunities: %w", err)
	}
	stats["active_opportunities"] = active

	// Average spread
	var avgSpread float64
	err = t.db.QueryRow(`
		SELECT COALESCE(AVG(spread_percent), 0)
		FROM arbitrage_opportunities
		WHERE detected_at > NOW() - INTERVAL '24 hours'
	`).Scan(&avgSpread)
	if err != nil {
		return nil, fmt.Errorf("failed to calculate average spread: %w", err)
	}
	stats["avg_spread_24h"] = avgSpread

	// Max spread
	var maxSpread float64
	err = t.db.QueryRow(`
		SELECT COALESCE(MAX(spread_percent), 0)
		FROM arbitrage_opportunities
		WHERE detected_at > NOW() - INTERVAL '24 hours'
	`).Scan(&maxSpread)
	if err != nil {
		return nil, fmt.Errorf("failed to find max spread: %w", err)
	}
	stats["max_spread_24h"] = maxSpread

	// Opportunities by exchange pair
	rows, err := t.db.Query(`
		SELECT buy_exchange, sell_exchange, COUNT(*) as count
		FROM arbitrage_opportunities
		WHERE detected_at > NOW() - INTERVAL '24 hours'
		GROUP BY buy_exchange, sell_exchange
		ORDER BY count DESC
		LIMIT 10
	`)
	if err != nil {
		return nil, fmt.Errorf("failed to query exchange pairs: %w", err)
	}
	defer rows.Close()

	exchangePairs := make([]map[string]interface{}, 0)
	for rows.Next() {
		var buyEx, sellEx string
		var count int
		if err := rows.Scan(&buyEx, &sellEx, &count); err != nil {
			continue
		}
		exchangePairs = append(exchangePairs, map[string]interface{}{
			"buy_exchange":  buyEx,
			"sell_exchange": sellEx,
			"count":         count,
		})
	}
	stats["top_exchange_pairs"] = exchangePairs

	return stats, nil
}

// ExpireOldOpportunities marks old opportunities as expired
func (t *TimescaleStorage) ExpireOldOpportunities(ttlSeconds int) (int64, error) {
	query := `
		UPDATE arbitrage_opportunities
		SET expired_at = NOW()
		WHERE expired_at IS NULL
		  AND detected_at < NOW() - INTERVAL '%d seconds'
		  AND executed = FALSE
	`

	result, err := t.db.Exec(fmt.Sprintf(query, ttlSeconds))
	if err != nil {
		return 0, fmt.Errorf("failed to expire old opportunities: %w", err)
	}

	rowsAffected, err := result.RowsAffected()
	if err != nil {
		return 0, fmt.Errorf("failed to get rows affected: %w", err)
	}

	if rowsAffected > 0 {
		t.logger.WithField("count", rowsAffected).Info("Expired old opportunities")
	}

	return rowsAffected, nil
}

// Close closes the database connection
func (t *TimescaleStorage) Close() error {
	return t.db.Close()
}
