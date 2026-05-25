package service

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"time"

	"thales/orchestrator/internal/models"
)

// TrendClient is an HTTP client for the Trend Engine
type TrendClient struct {
	httpURL string
	client  *http.Client
}

// trendSignalResponse represents the JSON response from the /signal endpoint
type trendSignalResponse struct {
	ID         string             `json:"id"`
	Symbol     string             `json:"symbol"`
	Signal     string             `json:"signal"`
	Confidence float64            `json:"confidence"`
	Model      string             `json:"model"`
	Indicators map[string]float64 `json:"indicators"`
	Timestamp  string             `json:"timestamp"`
}

// NewTrendClient creates a new Trend Engine HTTP client
func NewTrendClient(address string) *TrendClient {
	return &TrendClient{
		httpURL: address,
		client: &http.Client{
			Timeout: 10 * time.Second,
		},
	}
}

// Close closes the HTTP client (no-op)
func (tc *TrendClient) Close() error {
	return nil
}

// GetSignal retrieves a trading signal for a symbol
func (tc *TrendClient) GetSignal(ctx context.Context, symbol, userID string) (*models.TradingSignal, error) {
	url := tc.httpURL + "/signal/" + symbol

	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, fmt.Errorf("failed to create request: %w", err)
	}

	resp, err := tc.client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("failed to get signal: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("trend engine returned status %d: %s", resp.StatusCode, string(body))
	}

	var trendResp trendSignalResponse
	if err := json.NewDecoder(resp.Body).Decode(&trendResp); err != nil {
		return nil, fmt.Errorf("failed to decode signal response: %w", err)
	}

	signal := &models.TradingSignal{
		ID:         trendResp.ID,
		Symbol:     trendResp.Symbol,
		Signal:     trendResp.Signal,
		Confidence: trendResp.Confidence,
		Model:      trendResp.Model,
		Indicators: trendResp.Indicators,
		Timestamp:  time.Now(),
	}

	return signal, nil
}

// GetIndicators retrieves technical indicators for a symbol
func (tc *TrendClient) GetIndicators(ctx context.Context, symbol string) (map[string]float64, error) {
	url := tc.httpURL + "/indicators/" + symbol

	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, fmt.Errorf("failed to create request: %w", err)
	}

	resp, err := tc.client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("failed to get indicators: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("trend engine returned status %d: %s", resp.StatusCode, string(body))
	}

	var respData struct {
		Indicators map[string]float64 `json:"indicators"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&respData); err != nil {
		return nil, fmt.Errorf("failed to decode indicators response: %w", err)
	}

	return respData.Indicators, nil
}
