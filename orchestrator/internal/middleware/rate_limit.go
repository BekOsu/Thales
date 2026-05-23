package middleware

import (
	"net/http"
	"sync"
	"time"

	"github.com/gin-gonic/gin"
)

// Simple in-memory rate limiter
// In production, use Redis for distributed rate limiting

type rateLimiter struct {
	requests map[string][]time.Time
	mu       sync.RWMutex
}

var limiter = &rateLimiter{
	requests: make(map[string][]time.Time),
}

// RateLimitMiddleware limits API requests per user based on subscription tier
func RateLimitMiddleware() gin.HandlerFunc {
	return func(c *gin.Context) {
		userID := c.GetString("user_id")
		tier := c.GetString("subscription_tier")

		// Get rate limit for tier
		limit := getRateLimitForTier(tier)

		// Check rate limit
		if !limiter.allow(userID, limit) {
			c.JSON(http.StatusTooManyRequests, gin.H{
				"error": "Rate limit exceeded",
				"tier":  tier,
				"limit": limit,
			})
			c.Abort()
			return
		}

		c.Next()
	}
}

// getRateLimitForTier returns requests per hour based on tier
func getRateLimitForTier(tier string) int {
	limits := map[string]int{
		"free":         100,   // 100 requests/hour
		"starter":      1000,  // 1000 requests/hour
		"professional": 10000, // 10000 requests/hour
		"enterprise":   -1,    // Unlimited
	}

	if limit, ok := limits[tier]; ok {
		return limit
	}
	return 100 // Default to free tier
}

// allow checks if the user is within their rate limit
func (rl *rateLimiter) allow(userID string, limit int) bool {
	if limit == -1 {
		return true // Unlimited
	}

	rl.mu.Lock()
	defer rl.mu.Unlock()

	now := time.Now()
	oneHourAgo := now.Add(-1 * time.Hour)

	// Get user's requests
	requests := rl.requests[userID]

	// Filter out requests older than 1 hour
	validRequests := []time.Time{}
	for _, req := range requests {
		if req.After(oneHourAgo) {
			validRequests = append(validRequests, req)
		}
	}

	// Check if under limit
	if len(validRequests) >= limit {
		return false
	}

	// Add current request
	validRequests = append(validRequests, now)
	rl.requests[userID] = validRequests

	return true
}
