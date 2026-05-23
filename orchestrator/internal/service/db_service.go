package service

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"time"

	_ "github.com/lib/pq"

	"thales/orchestrator/internal/models"
)

type DBService struct {
	db *sql.DB
}

func NewDBService(databaseURL string) (*DBService, error) {
	db, err := sql.Open("postgres", databaseURL)
	if err != nil {
		return nil, fmt.Errorf("failed to open database: %w", err)
	}

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	if err := db.PingContext(ctx); err != nil {
		return nil, fmt.Errorf("failed to connect to database: %w", err)
	}

	db.SetMaxOpenConns(25)
	db.SetMaxIdleConns(5)
	db.SetConnMaxLifetime(5 * time.Minute)

	return &DBService{db: db}, nil
}

func (d *DBService) Close() error {
	return d.db.Close()
}

func (d *DBService) GetSignalHistory(ctx context.Context, userID string, limit int) ([]models.TradingSignal, error) {
	query := `
		SELECT id, symbol, signal_type, confidence, model_name, indicators, created_at
		FROM trading_signals
		WHERE user_id = $1
		ORDER BY created_at DESC
		LIMIT $2
	`

	rows, err := d.db.QueryContext(ctx, query, userID, limit)
	if err != nil {
		return nil, fmt.Errorf("failed to query signal history: %w", err)
	}
	defer rows.Close()

	var signals []models.TradingSignal

	for rows.Next() {
		var id, symbol, signalType, modelName string
		var confidence float64
		var indicatorsJSON []byte
		var createdAt time.Time

		if err := rows.Scan(&id, &symbol, &signalType, &confidence, &modelName, &indicatorsJSON, &createdAt); err != nil {
			return nil, fmt.Errorf("failed to scan signal row: %w", err)
		}

		indicators := make(map[string]float64)
		if indicatorsJSON != nil {
			if err := json.Unmarshal(indicatorsJSON, &indicators); err != nil {
				return nil, fmt.Errorf("failed to unmarshal indicators: %w", err)
			}
		}

		signals = append(signals, models.TradingSignal{
			ID:         id,
			Symbol:     symbol,
			Signal:     signalType,
			Confidence: confidence,
			Model:      modelName,
			Indicators: indicators,
			Timestamp:  createdAt,
		})
	}

	if err := rows.Err(); err != nil {
		return nil, fmt.Errorf("error iterating signal rows: %w", err)
	}

	if signals == nil {
		signals = []models.TradingSignal{}
	}

	return signals, nil
}

func (d *DBService) GetPortfolio(ctx context.Context, userID string) (*models.Portfolio, error) {
	var cashBalance, totalValue float64
	var updatedAt time.Time

	query := `
		SELECT cash_balance, total_value, updated_at
		FROM portfolios
		WHERE user_id = $1
	`

	err := d.db.QueryRowContext(ctx, query, userID).Scan(&cashBalance, &totalValue, &updatedAt)

	if err == sql.ErrNoRows {
		defaultCash := 10000.0
		insertQuery := `
			INSERT INTO portfolios (user_id, cash_balance, total_value, created_at, updated_at)
			VALUES ($1, $2, $2, NOW(), NOW())
			ON CONFLICT (user_id) DO UPDATE
			SET updated_at = NOW()
			RETURNING cash_balance, total_value, updated_at
		`

		err = d.db.QueryRowContext(ctx, insertQuery, userID, defaultCash).Scan(&cashBalance, &totalValue, &updatedAt)
		if err != nil {
			return nil, fmt.Errorf("failed to create default portfolio: %w", err)
		}
	} else if err != nil {
		return nil, fmt.Errorf("failed to query portfolio: %w", err)
	}

	posQuery := `
		SELECT symbol, quantity, average_price, current_price, unrealized_pnl, opened_at
		FROM positions
		WHERE user_id = $1 AND closed_at IS NULL
		ORDER BY opened_at DESC
	`

	rows, err := d.db.QueryContext(ctx, posQuery, userID)
	if err != nil {
		return nil, fmt.Errorf("failed to query positions: %w", err)
	}
	defer rows.Close()

	var positions []models.Position

	for rows.Next() {
		var symbol string
		var quantity, avgPrice float64
		var currentPrice, unrealizedPnL sql.NullFloat64
		var openedAt time.Time

		if err := rows.Scan(&symbol, &quantity, &avgPrice, &currentPrice, &unrealizedPnL, &openedAt); err != nil {
			return nil, fmt.Errorf("failed to scan position row: %w", err)
		}

		positions = append(positions, models.Position{
			Symbol:        symbol,
			Quantity:      quantity,
			AveragePrice:  avgPrice,
			CurrentPrice:  currentPrice.Float64,
			UnrealizedPnL: unrealizedPnL.Float64,
			OpenedAt:      openedAt,
		})
	}

	if err := rows.Err(); err != nil {
		return nil, fmt.Errorf("error iterating position rows: %w", err)
	}

	if positions == nil {
		positions = []models.Position{}
	}

	return &models.Portfolio{
		UserID:      userID,
		CashBalance: cashBalance,
		TotalValue:  totalValue,
		Positions:   positions,
		UpdatedAt:   updatedAt,
	}, nil
}

func (d *DBService) GetOHLCV(ctx context.Context, symbol, exchange, timeframe string, limit int) ([]models.OHLCV, error) {
	query := `
		SELECT time, open, high, low, close, volume
		FROM market_data
		WHERE symbol = $1 AND exchange = $2
		ORDER BY time DESC
		LIMIT $3
	`

	rows, err := d.db.QueryContext(ctx, query, symbol, exchange, limit)
	if err != nil {
		return nil, fmt.Errorf("failed to query OHLCV data: %w", err)
	}
	defer rows.Close()

	var candles []models.OHLCV

	for rows.Next() {
		var ts time.Time
		var open, high, low, close, volume float64

		if err := rows.Scan(&ts, &open, &high, &low, &close, &volume); err != nil {
			return nil, fmt.Errorf("failed to scan OHLCV row: %w", err)
		}

		candles = append(candles, models.OHLCV{
			Timestamp: ts,
			Open:      open,
			High:      high,
			Low:       low,
			Close:     close,
			Volume:    volume,
		})
	}

	if err := rows.Err(); err != nil {
		return nil, fmt.Errorf("error iterating OHLCV rows: %w", err)
	}

	if candles == nil {
		candles = []models.OHLCV{}
	}

	return candles, nil
}
