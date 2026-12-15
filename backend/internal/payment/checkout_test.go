package payment

import (
	"context"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/prometheus/client_golang/prometheus"
	"sre-lab/backend/internal/obs"
	"sre-lab/backend/internal/resilience"
)

func TestBusinessDeclinesKeepRealBreakerClosedAndPropagateRequestID(t *testing.T) {
	old := prometheus.DefaultRegisterer
	prometheus.DefaultRegisterer = prometheus.NewRegistry()
	defer func() { prometheus.DefaultRegisterer = old }()
	calls := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Header.Get("X-Request-ID") != "checkout-test" {
			t.Error("request ID lost")
		}
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, `{"payment_id":"test","status":"declined","reason":"card_declined"}`)
	}))
	defer server.Close()
	cfg := resilience.DefaultConfig()
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	client := NewClient(server.URL, logger, cfg, resilience.NewMetrics())
	var ctx context.Context
	req := httptest.NewRequest("POST", "/api/orders", nil)
	req.Header.Set("X-Request-ID", "checkout-test")
	obs.WithRequestID(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) { ctx = r.Context() })).ServeHTTP(httptest.NewRecorder(), req)
	for i := 0; i < 6; i++ {
		_, _, err := client.Charge(ctx, "test", 100)
		var decline *BusinessDecline
		if !errors.As(err, &decline) {
			t.Fatalf("expected business decline, got %v", err)
		}
	}
	if calls != 6 || client.State() != "closed" {
		t.Fatalf("calls=%d state=%s", calls, client.State())
	}
}
