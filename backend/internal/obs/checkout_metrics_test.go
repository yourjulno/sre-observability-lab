package obs

import (
	"github.com/prometheus/client_golang/prometheus"
	"testing"
)

func TestCheckoutSeriesExistBeforeTraffic(t *testing.T) {
	oldRegisterer, oldGatherer := prometheus.DefaultRegisterer, prometheus.DefaultGatherer
	registry := prometheus.NewRegistry()
	prometheus.DefaultRegisterer, prometheus.DefaultGatherer = registry, registry
	defer func() { prometheus.DefaultRegisterer, prometheus.DefaultGatherer = oldRegisterer, oldGatherer }()
	b := NewBusinessMetrics()
	b.CheckoutAttempts.WithLabelValues("card_declined").Inc()
	families, err := registry.Gather()
	if err != nil {
		t.Fatal(err)
	}
	for _, family := range families {
		if family.GetName() != "backend_checkout_attempts_total" {
			continue
		}
		if len(family.Metric) != 6 {
			t.Fatalf("expected six bounded outcomes, got %d", len(family.Metric))
		}
		for _, metric := range family.Metric {
			if len(metric.Label) != 1 || metric.Label[0].GetName() != "result" {
				t.Fatal("unexpected labels")
			}
			want := 0.0
			if metric.Label[0].GetValue() == "card_declined" {
				want = 1
			}
			if metric.Counter.GetValue() != want {
				t.Fatal("business decline counted as another outcome")
			}
		}
		return
	}
	t.Fatal("checkout metric missing")
}
