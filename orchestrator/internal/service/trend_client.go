package service

import (
	"context"
	"fmt"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"

	"thales/orchestrator/internal/models"
)

// TrendClient is a gRPC client for the Trend Engine
type TrendClient struct {
	conn   *grpc.ClientConn
	// client pb.TrendServiceClient  // TODO: Add when proto is defined
}

// NewTrendClient creates a new Trend Engine client
func NewTrendClient(address string) (*TrendClient, error) {
	// Connect to Trend Engine gRPC server
	conn, err := grpc.Dial(address, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return nil, fmt.Errorf("failed to connect to trend engine: %w", err)
	}

	return &TrendClient{
		conn: conn,
		// client: pb.NewTrendServiceClient(conn),
	}, nil
}

// Close closes the gRPC connection
func (tc *TrendClient) Close() error {
	return tc.conn.Close()
}

// GetSignal retrieves a trading signal for a symbol
func (tc *TrendClient) GetSignal(ctx context.Context, symbol, userID string) (*models.TradingSignal, error) {
	// TODO: Implement actual gRPC call when proto is defined
	// For now, return mock data

	// ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	// defer cancel()

	// req := &pb.SignalRequest{
	// 	Symbol: symbol,
	// 	UserID: userID,
	// }

	// resp, err := tc.client.GetSignal(ctx, req)
	// if err != nil {
	// 	return nil, fmt.Errorf("failed to get signal: %w", err)
	// }

	// Mock response for development
	signal := &models.TradingSignal{
		ID:         "sig_" + fmt.Sprint(time.Now().Unix()),
		Symbol:     symbol,
		Signal:     "BUY", // BUY, SELL, HOLD
		Confidence: 0.72,
		Model:      "xgboost_v1",
		Indicators: map[string]float64{
			"rsi_14":     45.3,
			"macd":       123.45,
			"ema_20":     43100.0,
			"volume_24h": 1234567.89,
		},
		Timestamp: time.Now(),
	}

	return signal, nil
}

// GetIndicators retrieves technical indicators for a symbol
func (tc *TrendClient) GetIndicators(ctx context.Context, symbol string) (map[string]float64, error) {
	// TODO: Implement actual gRPC call

	// Mock indicators
	indicators := map[string]float64{
		"sma_20":     43050.0,
		"sma_50":     42800.0,
		"ema_20":     43100.0,
		"rsi_14":     45.3,
		"macd":       123.45,
		"macd_signal": 98.76,
		"bb_upper":   44000.0,
		"bb_middle":  43000.0,
		"bb_lower":   42000.0,
		"volume":     1234567.89,
	}

	return indicators, nil
}
