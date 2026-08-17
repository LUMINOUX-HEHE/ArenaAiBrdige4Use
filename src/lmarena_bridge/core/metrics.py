from __future__ import annotations

from typing import Any

from prometheus_client import REGISTRY, Counter, Histogram


class MetricsCollector:
    """Collects operational metrics using Prometheus client primitives.

    A single collector instance is used across the bridge so that counters and
    histograms are not reset between requests. The registry can be cleared for
    tests by calling ``reset()``.
    """

    _PREFIX = "lma_"

    def __init__(self) -> None:
        self._counters: dict[str, Counter] = {}
        self._histograms: dict[str, Histogram] = {}
        self._ensure_core_metrics()

    def _ensure_core_metrics(self) -> None:
        # Request-level metrics
        self.counter("requests_total", "Total requests processed")
        self.counter("requests_failed", "Requests that returned an error")
        self.counter("requests_success", "Requests completed successfully")
        # Upstream status code metrics
        self.counter("upstream_429_count", "Upstream rate-limit responses")
        self.counter("upstream_403_count", "Upstream forbidden responses")
        self.counter("upstream_401_count", "Upstream unauthorized responses")
        self.counter("upstream_5xx_count", "Upstream server errors")
        # Session health metrics
        self.counter("sessions_created", "Sessions created")
        self.counter("sessions_expired", "Sessions marked expired")
        self.counter("sessions_invalidated", "Sessions marked invalid")
        self.counter("sessions_replaced", "Session credentials replaced")
        # Conversation metrics
        self.counter("conversations_created", "Conversations created")
        self.counter("conversations_failed", "Conversations marked failed")
        self.counter("conversations_recovered", "Conversations recovered")
        # Health monitor metrics
        self.counter("health_monitor_invalidations", "Sessions invalidated by health monitor")
        self.counter("health_monitor_errors", "Errors during health monitor validation")
        # Latency histogram
        self.histogram(
            "request_latency_seconds",
            "Request latency in seconds",
            buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0],
        )

    def counter(self, name: str, description: str) -> Counter:
        full_name = f"{self._PREFIX}{name}"
        if full_name not in self._counters:
            self._counters[full_name] = Counter(full_name, description)
        return self._counters[full_name]

    def histogram(
        self, name: str, description: str, buckets: list[float] | None = None
    ) -> Histogram:
        full_name = f"{self._PREFIX}{name}"
        if full_name not in self._histograms:
            kwargs: dict[str, Any] = {}
            if buckets is not None:
                kwargs["buckets"] = buckets
            self._histograms[full_name] = Histogram(full_name, description, **kwargs)
        return self._histograms[full_name]

    def inc(self, name: str, amount: float = 1.0) -> None:
        self.counter(name, "").inc(amount)

    def observe_latency(self, seconds: float) -> None:
        self.histogram("request_latency_seconds", "").observe(seconds)

    def record_upstream_status(self, status: int) -> None:
        if status == 429:
            self.inc("upstream_429_count")
        elif status == 403:
            self.inc("upstream_403_count")
        elif status == 401:
            self.inc("upstream_401_count")
        elif status >= 500:
            self.inc("upstream_5xx_count")

    def snapshot(self) -> dict[str, Any]:
        """Return a human-readable snapshot of all registered metrics."""
        data: dict[str, Any] = {}
        for name, counter in self._counters.items():
            data[name] = counter._value.get()
        for name, hist in self._histograms.items():
            data[name] = {
                "count": hist._count.get(),  # type: ignore[attr-defined]
                "sum": hist._sum.get(),
            }
        return data

    def reset(self) -> None:
        """Reset all metrics. Useful for tests."""
        for counter in self._counters.values():
            counter._value.set(0)
        for hist in self._histograms.values():
            hist._count.set(0)  # type: ignore[attr-defined]
            hist._sum.set(0.0)
            # Bucket counters are internal and reset along with count/sum.

    def prometheus_metrics(self) -> bytes:
        from prometheus_client import generate_latest

        return generate_latest(REGISTRY)


# Global singleton shared across the bridge.
metrics_collector = MetricsCollector()
