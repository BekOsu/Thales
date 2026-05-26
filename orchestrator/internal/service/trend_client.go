package service

import (
	"context"
	"fmt"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"

	"thales/orchestrator/internal/models"
	pb "thales/orchestrator/proto"
)

// TrendClient is a gRPC client for the Trend Engine
type TrendClient struct {
	conn   *grpc.ClientConn
	client pb.TrendEngineServiceClient
}

// NewTrendClient creates a new Trend Engine gRPC client
func NewTrendClient(address string) (*TrendClient, error) {
	if address == "" {
		address = "trend-engine:50051"
	}
	conn, err := grpc.Dial(address, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return nil, fmt.Errorf("failed to connect to trend engine: %w", err)
	}
	return &TrendClient{
		conn:   conn,
		client: pb.NewTrendEngineServiceClient(conn),
	}, nil
}

// Close closes the gRPC connection
func (tc *TrendClient) Close() error {
	return tc.conn.Close()
}

// GetSignal retrieves a trading signal for a symbol via gRPC
func (tc *TrendClient) GetSignal(ctx context.Context, symbol, userID string) (*models.TradingSignal, error) {
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()

	req := &pb.SignalRequest{
		Symbol:    symbol,
		Exchange:  "binance",
		Timeframe: "1h",
		UserId:    userID,
	}

	resp, err := tc.client.GetSignal(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("gRPC GetSignal failed: %w", err)
	}

	// Convert indicators map (already map[string]float64)
	indicators := make(map[string]float64)
	for k, v := range resp.Indicators {
		indicators[k] = v
	}

	return &models.TradingSignal{
		ID:         resp.SignalId,
		Symbol:     resp.Symbol,
		Signal:     resp.Signal,
		Confidence: resp.Confidence,
		Model:      resp.Model,
		Indicators: indicators,
		Timestamp:  time.Unix(resp.Timestamp, 0),
	}, nil
}

// GetIndicators retrieves technical indicators for a symbol via gRPC
func (tc *TrendClient) GetIndicators(ctx context.Context, symbol string) (map[string]float64, error) {
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()

	req := &pb.IndicatorsRequest{
		Symbol:    symbol,
		Exchange:  "binance",
		Timeframe: "1h",
	}

	resp, err := tc.client.GetIndicators(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("gRPC GetIndicators failed: %w", err)
	}

	result := make(map[string]float64)
	for k, v := range resp.Indicators {
		result[k] = v
	}
	return result, nil
}
