package middleware

import (
	"net/http"
	"strconv"

	"github.com/gin-gonic/gin"
)

// AuthMiddleware reads Kong-injected identity headers and populates request context.
// Kong's post-function plugin always sets X-User-ID, X-Subscription-Tier, and
// X-Credits-Balance — either from the validated Keycloak JWT or from the
// anonymous consumer defaults (demo-user / starter / 500).
func AuthMiddleware() gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetHeader("X-User-ID")
		if userID == "" {
			c.JSON(http.StatusUnauthorized, gin.H{"error": "missing identity headers — is Kong running?"})
			c.Abort()
			return
		}

		tier := c.GetHeader("X-Subscription-Tier")
		if tier == "" {
			tier = "starter"
		}

		credits := 500
		if raw := c.GetHeader("X-Credits-Balance"); raw != "" {
			if v, err := strconv.Atoi(raw); err == nil {
				credits = v
			}
		}

		// Keycloak sub is always a UUID; "demo-user" signals the anonymous consumer.
		isAuthenticated := userID != "demo-user"

		c.Set("user_id", userID)
		c.Set("subscription_tier", tier)
		c.Set("credits_balance", credits)
		c.Set("is_authenticated", isAuthenticated)

		c.Next()
	}
}
