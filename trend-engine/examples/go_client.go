package main

/*
Sample Go client for Trend Engine gRPC service.

This demonstrates how the Trading Orchestrator can call the Trend Engine API.

To run this example:
1. Ensure Trend Engine service is running
2. Generate Go protobuf code:
   protoc --go_out=. --go_opt=paths=source_relative \
     --go-grpc_out=. --go-grpc_opt=paths=source_relative \
     ../proto/trend.proto
3. go run go_client.go
*/

import (
	"context"
	"fmt"
	"log"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"

	// Import generated proto (adjust path as needed)
	// pb "path/to/generated/trend"
)

// TrendEngineClient wraps the gRPC client
type TrendEngineClient struct {
	conn   *grpc.ClientConn
	client interface{} // Replace with pb.TrendEngineClient
	ctx    context.Context
}

// NewTrendEngineClient creates a new client connection
func NewTrendEngineClient(address string) (*TrendEngineClient, error) {
	// Set up connection with timeout
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	conn, err := grpc.DialContext(
		ctx,
		address,
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithBlock(),
	)
	if err != nil {
		return nil, fmt.Errorf("failed to connect: %w", err)
	}

	log.Printf("✅ Connected to Trend Engine at %s", address)

	return &TrendEngineClient{
		conn:   conn,
		client: nil, // Replace with pb.NewTrendEngineClient(conn)
		ctx:    context.Background(),
	}, nil
}

// Close closes the gRPC connection
func (c *TrendEngineClient) Close() error {
	if c.conn != nil {
		log.Println("✅ Connection closed")
		return c.conn.Close()
	}
	return nil
}

/*
// GetPrediction gets a price prediction for a symbol
func (c *TrendEngineClient) GetPrediction(
	symbol, exchange, timeframe string,
	horizon int32,
	modelType string,
) (*pb.PredictionResponse, error) {
	ctx, cancel := context.WithTimeout(c.ctx, 30*time.Second)
	defer cancel()

	req := &pb.PredictionRequest{
		Symbol:    symbol,
		Exchange:  exchange,
		Timeframe: timeframe,
		Horizon:   horizon,
		ModelType: modelType,
	}

	resp, err := c.client.GetPrediction(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("prediction request failed: %w", err)
	}

	// Log result
	log.Printf("\n📊 Prediction for %s:", symbol)
	log.Printf("   Current Price: $%.2f", resp.CurrentPrice)
	log.Printf("   Predicted Price: $%.2f", resp.PredictedPrice)
	log.Printf("   Change: %+.2f%%", resp.PriceChangePct)
	log.Printf("   Direction: %s", resp.Direction)
	log.Printf("   Confidence: %.1f%%", resp.Confidence*100)

	return resp, nil
}

// GetSignal gets a trading signal for a symbol
func (c *TrendEngineClient) GetSignal(
	symbol, exchange, timeframe string,
) (*pb.SignalResponse, error) {
	ctx, cancel := context.WithTimeout(c.ctx, 30*time.Second)
	defer cancel()

	req := &pb.SignalRequest{
		Symbol:    symbol,
		Exchange:  exchange,
		Timeframe: timeframe,
	}

	resp, err := c.client.GetSignal(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("signal request failed: %w", err)
	}

	// Log result
	log.Printf("\n📈 Signal for %s:", symbol)
	log.Printf("   Signal: %s", resp.Signal)
	log.Printf("   Confidence: %.1f%%", resp.Confidence*100)
	log.Printf("   Expected Return: %+.2f%%", resp.ExpectedReturn*100)
	log.Printf("   Reason: %s", resp.Reason)

	if resp.Indicators != nil {
		log.Println("\n   Technical Indicators:")
		log.Printf("   - RSI: %.2f", resp.Indicators.Rsi)
		log.Printf("   - MACD: %.2f", resp.Indicators.Macd)
		log.Printf("   - ADX: %.2f", resp.Indicators.Adx)
	}

	return resp, nil
}

// GetBatchPredictions gets predictions for multiple symbols
func (c *TrendEngineClient) GetBatchPredictions(
	symbols []string,
	exchange, timeframe string,
) (*pb.BatchPredictionResponse, error) {
	ctx, cancel := context.WithTimeout(c.ctx, 60*time.Second)
	defer cancel()

	// Build requests
	var requests []*pb.PredictionRequest
	for _, symbol := range symbols {
		requests = append(requests, &pb.PredictionRequest{
			Symbol:    symbol,
			Exchange:  exchange,
			Timeframe: timeframe,
			Horizon:   6,
			ModelType: "ensemble",
		})
	}

	req := &pb.BatchPredictionRequest{
		Requests: requests,
	}

	resp, err := c.client.GetBatchPredictions(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("batch prediction request failed: %w", err)
	}

	// Log results
	log.Printf("\n📊 Batch Predictions for %d symbols:", len(symbols))
	for _, pred := range resp.Predictions {
		log.Printf("   %s: $%.2f (%+.2f%%) - %s",
			pred.Symbol,
			pred.PredictedPrice,
			pred.PriceChangePct,
			pred.Direction,
		)
	}

	return resp, nil
}

// GetModelMetrics retrieves model performance metrics
func (c *TrendEngineClient) GetModelMetrics(
	symbol, modelType string,
) (*pb.MetricsResponse, error) {
	ctx, cancel := context.WithTimeout(c.ctx, 10*time.Second)
	defer cancel()

	req := &pb.MetricsRequest{
		Symbol:    symbol,
		ModelType: modelType,
	}

	resp, err := c.client.GetModelMetrics(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("metrics request failed: %w", err)
	}

	// Log results
	log.Printf("\n📈 Model Metrics for %s (%s):", symbol, modelType)
	log.Printf("   RMSE: %.4f", resp.Rmse)
	log.Printf("   MAE: %.4f", resp.Mae)
	log.Printf("   R² Score: %.4f", resp.R2Score)
	log.Printf("   Directional Accuracy: %.1f%%", resp.DirectionalAccuracy*100)
	log.Printf("   Training Samples: %d", resp.TrainingSamples)

	return resp, nil
}

// TrainModel triggers model training
func (c *TrendEngineClient) TrainModel(
	symbol, exchange, modelType string,
	forceRetrain bool,
) (*pb.TrainingResponse, error) {
	// Use longer timeout for training
	ctx, cancel := context.WithTimeout(c.ctx, 15*time.Minute)
	defer cancel()

	req := &pb.TrainingRequest{
		Symbol:       symbol,
		Exchange:     exchange,
		ModelType:    modelType,
		ForceRetrain: forceRetrain,
	}

	log.Printf("\n🔄 Starting training for %s...", symbol)
	start := time.Now()

	resp, err := c.client.TrainModel(ctx, req)
	if err != nil {
		return nil, fmt.Errorf("training request failed: %w", err)
	}

	duration := time.Since(start)

	if resp.Success {
		log.Printf("✅ Training completed in %s", duration)
		log.Printf("   %s", resp.Message)

		if resp.Metrics != nil {
			log.Printf("   RMSE: %.4f", resp.Metrics.Rmse)
			log.Printf("   MAE: %.4f", resp.Metrics.Mae)
			log.Printf("   R²: %.4f", resp.Metrics.R2Score)
		}
	} else {
		log.Printf("❌ Training failed: %s", resp.Message)
	}

	return resp, nil
}
*/

// Example usage for Trading Orchestrator integration
func main() {
	log.Println("=" + strings.Repeat("=", 59))
	log.Println("Trend Engine gRPC Client - Go Example")
	log.Println("=" + strings.Repeat("=", 59))

	// Initialize client
	client, err := NewTrendEngineClient("localhost:50051")
	if err != nil {
		log.Fatalf("Failed to create client: %v", err)
	}
	defer client.Close()

	/*
		// Example 1: Get single prediction
		log.Println("\n1. Single Prediction Example")
		log.Println(strings.Repeat("-", 60))
		_, err = client.GetPrediction(
			"BTC/USDT",
			"binance",
			"1h",
			6,
			"ensemble",
		)
		if err != nil {
			log.Printf("Error: %v", err)
		}

		// Example 2: Get trading signal
		log.Println("\n2. Trading Signal Example")
		log.Println(strings.Repeat("-", 60))
		_, err = client.GetSignal(
			"ETH/USDT",
			"binance",
			"4h",
		)
		if err != nil {
			log.Printf("Error: %v", err)
		}

		// Example 3: Batch predictions
		log.Println("\n3. Batch Predictions Example")
		log.Println(strings.Repeat("-", 60))
		symbols := []string{"BTC/USDT", "ETH/USDT", "SOL/USDT"}
		_, err = client.GetBatchPredictions(symbols, "binance", "1h")
		if err != nil {
			log.Printf("Error: %v", err)
		}

		// Example 4: Model metrics
		log.Println("\n4. Model Metrics Example")
		log.Println(strings.Repeat("-", 60))
		_, err = client.GetModelMetrics("BTC/USDT", "ensemble")
		if err != nil {
			log.Printf("Error: %v", err)
		}

		// Example 5: Train model (commented out - takes time)
		// log.Println("\n5. Model Training Example")
		// log.Println(strings.Repeat("-", 60))
		// _, err = client.TrainModel("BTC/USDT", "binance", "ensemble", true)
		// if err != nil {
		// 	log.Printf("Error: %v", err)
		// }
	*/

	log.Println("\n" + strings.Repeat("=", 60))
	log.Println("Examples completed!")
	log.Println("Note: Uncomment code after generating Go protobuf files")
	log.Println(strings.Repeat("=", 60))
}

/*
Integration Example for Trading Orchestrator:

// In your orchestrator/internal/services/trend_engine.go:

package services

import (
	"context"
	"fmt"
	"time"

	pb "thales/proto/trend"
	"google.golang.org/grpc"
)

type TrendEngineService struct {
	client pb.TrendEngineClient
	conn   *grpc.ClientConn
}

func NewTrendEngineService(address string) (*TrendEngineService, error) {
	conn, err := grpc.Dial(address, grpc.WithInsecure())
	if err != nil {
		return nil, err
	}

	return &TrendEngineService{
		client: pb.NewTrendEngineClient(conn),
		conn:   conn,
	}, nil
}

func (s *TrendEngineService) GetTrendSignal(ctx context.Context, symbol string) (*pb.SignalResponse, error) {
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()

	req := &pb.SignalRequest{
		Symbol:    symbol,
		Exchange:  "binance",
		Timeframe: "1h",
	}

	return s.client.GetSignal(ctx, req)
}

func (s *TrendEngineService) Close() error {
	return s.conn.Close()
}

// In your HTTP handler (orchestrator/internal/handlers/trading.go):

func (h *TradingHandler) GetTrendSignal(w http.ResponseWriter, r *http.Request) {
	symbol := r.URL.Query().Get("symbol")

	// Deduct credits (50 credits for trend signal)
	err := h.creditService.DeductCredits(r.Context(), userID, 50, "Trend Signal: "+symbol)
	if err != nil {
		respondError(w, http.StatusPaymentRequired, "Insufficient credits")
		return
	}

	// Get signal from Trend Engine
	signal, err := h.trendEngine.GetTrendSignal(r.Context(), symbol)
	if err != nil {
		respondError(w, http.StatusInternalServerError, "Failed to get signal")
		return
	}

	respondJSON(w, http.StatusOK, signal)
}
*/
