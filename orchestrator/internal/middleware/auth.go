package middleware

import (
	"net/http"
	"strings"

	"github.com/gin-gonic/gin"
)

// AuthMiddleware validates the user authentication (Keycloak integration)
func AuthMiddleware() gin.HandlerFunc {
	return func(c *gin.Context) {
		// Check for X-User-ID header (passed from API Gateway after Keycloak validation)
		userID := c.GetHeader("X-User-ID")
		if userID == "" {
			c.JSON(http.StatusUnauthorized, gin.H{
				"error": "Missing X-User-ID header",
			})
			c.Abort()
			return
		}

		// Check for API key (optional, for programmatic access)
		apiKey := c.GetHeader("X-API-Key")

		// Validate API key if provided
		if apiKey != "" {
			if !validateAPIKey(apiKey, userID) {
				c.JSON(http.StatusUnauthorized, gin.H{
					"error": "Invalid API key",
				})
				c.Abort()
				return
			}
		}

		// Store user ID in context for handlers
		c.Set("user_id", userID)

		// Check subscription tier
		tier := c.GetHeader("X-Subscription-Tier")
		if tier == "" {
			tier = "free" // Default to free tier
		}
		c.Set("subscription_tier", tier)

		c.Next()
	}
}

// validateAPIKey validates the API key against the database
// TODO: Implement actual validation logic
func validateAPIKey(apiKey, userID string) bool {
	// In production, query database to validate API key
	// For now, accept any non-empty API key
	return strings.HasPrefix(apiKey, "sk-")
}
