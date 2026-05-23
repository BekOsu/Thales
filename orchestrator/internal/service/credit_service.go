package service

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
)

// CreditService handles credit operations
type CreditService struct {
	baseURL string
	client  *http.Client
}

// NewCreditService creates a new credit service client
func NewCreditService(baseURL string) *CreditService {
	return &CreditService{
		baseURL: baseURL,
		client:  &http.Client{},
	}
}

// Credit costs for different operations
const (
	CostTrendSignal      = 50
	CostArbitrageScan    = 20
	CostBacktestRun      = 100
	CostMarketAnalysisLLM = 30
	CostPaperTrade       = 10
)

// DeductCredits deducts credits from user account
func (cs *CreditService) DeductCredits(userID string, amount int, reason string) error {
	if cs.baseURL == "" {
		return nil
	}

	payload := map[string]interface{}{
		"user_id": userID,
		"amount":  amount,
		"reason":  reason,
	}

	body, err := json.Marshal(payload)
	if err != nil {
		return fmt.Errorf("failed to marshal request: %w", err)
	}

	req, err := http.NewRequest("POST", cs.baseURL+"/api/v1/credits/deduct", bytes.NewBuffer(body))
	if err != nil {
		return fmt.Errorf("failed to create request: %w", err)
	}

	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-User-ID", userID)

	resp, err := cs.client.Do(req)
	if err != nil {
		return fmt.Errorf("failed to deduct credits: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode == http.StatusPaymentRequired {
		return fmt.Errorf("insufficient credits")
	}

	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("credit deduction failed with status: %d", resp.StatusCode)
	}

	return nil
}

// GetBalance retrieves user's current credit balance
func (cs *CreditService) GetBalance(userID string) (int, error) {
	if cs.baseURL == "" {
		return 999999, nil
	}

	req, err := http.NewRequest("GET", cs.baseURL+"/api/v1/credits/balance", nil)
	if err != nil {
		return 0, fmt.Errorf("failed to create request: %w", err)
	}

	req.Header.Set("X-User-ID", userID)

	resp, err := cs.client.Do(req)
	if err != nil {
		return 0, fmt.Errorf("failed to get balance: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return 0, fmt.Errorf("failed to get balance, status: %d", resp.StatusCode)
	}

	var result struct {
		Balance int `json:"balance"`
	}

	if err := json.NewDecoder(resp.Body).Decode(&result); err != nil {
		return 0, fmt.Errorf("failed to decode response: %w", err)
	}

	return result.Balance, nil
}

// CheckSufficientCredits checks if user has enough credits
func (cs *CreditService) CheckSufficientCredits(userID string, required int) (bool, error) {
	balance, err := cs.GetBalance(userID)
	if err != nil {
		return false, err
	}

	return balance >= required, nil
}
