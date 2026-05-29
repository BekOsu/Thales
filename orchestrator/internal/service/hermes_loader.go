package service

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"

	"gopkg.in/yaml.v3"
)

// HermesSpec represents the hermes.yaml structure
type HermesSpec struct {
	Project string       `yaml:"project"`
	Tools   []ToolEntry  `yaml:"tools"`
	Agents  []AgentEntry `yaml:"agents"`
}

// ToolEntry represents a tool registration in hermes.yaml
type ToolEntry struct {
	Name       string                 `yaml:"name"`
	Description string                `yaml:"description"`
	URL        string                 `yaml:"url"`
	Method     string                 `yaml:"method"`
	Headers    map[string]string      `yaml:"headers,omitempty"`
	Parameters map[string]interface{} `yaml:"parameters,omitempty"`
}

// AgentEntry represents an agent routing entry in hermes.yaml
type AgentEntry struct {
	Name        string `yaml:"name"`
	DifyMode    string `yaml:"dify_mode"`
	DifyAppKey  string `yaml:"dify_app_key"`
}

// ToolRegistration is the payload for POST /v1/tools/register
type ToolRegistration struct {
	Name       string                 `json:"name"`
	Description string                `json:"description"`
	URL        string                 `json:"url"`
	Method     string                 `json:"method"`
	Headers    map[string]string      `json:"headers,omitempty"`
	Parameters map[string]interface{} `json:"parameters,omitempty"`
	GlobalAccess bool                 `json:"global_access"`
}

// AgentRouting is the payload for POST /v1/agents/routing
type AgentRouting struct {
	Name       string `json:"name"`
	DifyAppKey string `json:"dify_app_key"`
	DifyMode   string `json:"dify_mode"`
}

// SyncHermesYAML loads a hermes.yaml file and registers tools and agents with Hermes.
// If the yaml file doesn't exist, it returns nil silently.
// Non-fatal failures (single tool/agent) are logged but don't cause the function to return an error.
func SyncHermesYAML(ctx context.Context, yamlPath, hermesURL, apiKey string) error {
	// Check if file exists
	if _, err := os.Stat(yamlPath); os.IsNotExist(err) {
		log.Printf("No %s found — skipping Hermes sync", yamlPath)
		return nil
	}

	// Read and parse YAML
	data, err := os.ReadFile(yamlPath)
	if err != nil {
		return fmt.Errorf("failed to read %s: %w", yamlPath, err)
	}

	var spec HermesSpec
	if err := yaml.Unmarshal(data, &spec); err != nil {
		return fmt.Errorf("failed to parse %s: %w", yamlPath, err)
	}

	client := &http.Client{}
	authHeader := fmt.Sprintf("Bearer %s", apiKey)

	// Register tools
	for _, tool := range spec.Tools {
		reg := ToolRegistration{
			Name:         tool.Name,
			Description:  tool.Description,
			URL:          tool.URL,
			Method:       tool.Method,
			Headers:      tool.Headers,
			Parameters:   tool.Parameters,
			GlobalAccess: false,
		}

		if err := registerTool(ctx, client, hermesURL, authHeader, &reg); err != nil {
			log.Printf("Failed to register tool %s: %v", tool.Name, err)
			// Continue on non-fatal error
			continue
		}
		log.Printf("Registered tool: %s", tool.Name)
	}

	// Register agents
	for _, agent := range spec.Agents {
		routing := AgentRouting{
			Name:       agent.Name,
			DifyAppKey: agent.DifyAppKey,
			DifyMode:   agent.DifyMode,
		}

		if err := registerAgent(ctx, client, hermesURL, authHeader, &routing); err != nil {
			log.Printf("Failed to register agent routing %s: %v", agent.Name, err)
			// Continue on non-fatal error
			continue
		}

		if agent.DifyAppKey != "" {
			log.Printf("Registered agent routing: %s (%s)", agent.Name, agent.DifyMode)
		} else {
			difyURL := os.Getenv("DIFY_BASE_URL")
			if difyURL == "" {
				difyURL = "http://localhost:3001"
			}
			log.Printf("Registered agent stub '%s' — set dify_app_key in hermes.yaml after building the app in Dify at %s",
				agent.Name, difyURL)
		}
	}

	return nil
}

// registerTool makes a POST request to /v1/tools/register
func registerTool(ctx context.Context, client *http.Client, hermesURL, authHeader string, tool *ToolRegistration) error {
	body, err := json.Marshal(tool)
	if err != nil {
		return fmt.Errorf("failed to marshal tool: %w", err)
	}

	url := fmt.Sprintf("%s/v1/tools/register", hermesURL)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return fmt.Errorf("failed to create request: %w", err)
	}

	req.Header.Set("Authorization", authHeader)
	req.Header.Set("Content-Type", "application/json")

	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		respBody, _ := io.ReadAll(resp.Body)
		return fmt.Errorf("unexpected status %d: %s", resp.StatusCode, string(respBody))
	}

	return nil
}

// registerAgent makes a POST request to /v1/agents/routing
func registerAgent(ctx context.Context, client *http.Client, hermesURL, authHeader string, agent *AgentRouting) error {
	body, err := json.Marshal(agent)
	if err != nil {
		return fmt.Errorf("failed to marshal agent: %w", err)
	}

	url := fmt.Sprintf("%s/v1/agents/routing", hermesURL)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return fmt.Errorf("failed to create request: %w", err)
	}

	req.Header.Set("Authorization", authHeader)
	req.Header.Set("Content-Type", "application/json")

	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		respBody, _ := io.ReadAll(resp.Body)
		return fmt.Errorf("unexpected status %d: %s", resp.StatusCode, string(respBody))
	}

	return nil
}
