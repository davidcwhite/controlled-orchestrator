"""
Metrics collection for workflow observability.

Provides counters and histograms for tracking workflow performance.
Initially logs metrics; can be extended to Prometheus/StatsD.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Optional

from src.observability.logging import get_logger

logger = get_logger("orchestrator.metrics")


@dataclass
class Counter:
    """Thread-safe counter metric."""
    name: str
    description: str
    value: int = 0
    _lock: Lock = field(default_factory=Lock, repr=False)
    
    def inc(self, amount: int = 1) -> None:
        """Increment counter."""
        with self._lock:
            self.value += amount
    
    def get(self) -> int:
        """Get current value."""
        with self._lock:
            return self.value


@dataclass
class Histogram:
    """
    Simple histogram for latency tracking.
    
    Tracks min, max, sum, count for calculating avg.
    """
    name: str
    description: str
    count: int = 0
    sum_value: float = 0.0
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    _lock: Lock = field(default_factory=Lock, repr=False)
    
    def observe(self, value: float) -> None:
        """Record an observation."""
        with self._lock:
            self.count += 1
            self.sum_value += value
            if self.min_value is None or value < self.min_value:
                self.min_value = value
            if self.max_value is None or value > self.max_value:
                self.max_value = value
    
    def get_stats(self) -> dict:
        """Get histogram statistics."""
        with self._lock:
            return {
                "count": self.count,
                "sum": self.sum_value,
                "avg": self.sum_value / self.count if self.count > 0 else 0,
                "min": self.min_value,
                "max": self.max_value,
            }


class MetricsRegistry:
    """
    Central registry for all metrics.
    
    Provides singleton access to workflow metrics.
    """
    
    _instance: Optional["MetricsRegistry"] = None
    _lock: Lock = Lock()
    
    def __new__(cls) -> "MetricsRegistry":
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance
    
    def __init__(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        
        # Counters
        self.workflow_runs_total = Counter(
            "workflow_runs_total",
            "Total number of workflow runs started",
        )
        self.workflow_runs_completed = Counter(
            "workflow_runs_completed",
            "Total number of workflow runs completed successfully",
        )
        self.workflow_runs_failed = Counter(
            "workflow_runs_failed",
            "Total number of workflow runs that failed",
        )
        self.workflow_runs_paused = Counter(
            "workflow_runs_paused",
            "Total number of workflow runs paused for approval",
        )
        self.node_executions_total = Counter(
            "node_executions_total",
            "Total number of node executions",
        )
        self.node_failures_total = Counter(
            "node_failures_total",
            "Total number of node failures",
        )
        self.validation_errors_total = Counter(
            "validation_errors_total",
            "Total number of validation errors",
        )
        self.trades_processed_total = Counter(
            "trades_processed_total",
            "Total number of trades processed",
        )
        
        # Histograms
        self.workflow_duration_ms = Histogram(
            "workflow_duration_ms",
            "Workflow execution duration in milliseconds",
        )
        self.node_duration_ms = Histogram(
            "node_duration_ms",
            "Node execution duration in milliseconds",
        )
        self.fetch_trades_duration_ms = Histogram(
            "fetch_trades_duration_ms",
            "Trade fetch duration in milliseconds",
        )
        
        # Per-node histograms
        self._node_histograms: dict[str, Histogram] = {}
    
    def get_node_histogram(self, node_name: str) -> Histogram:
        """Get or create histogram for a specific node."""
        if node_name not in self._node_histograms:
            self._node_histograms[node_name] = Histogram(
                f"node_{node_name}_duration_ms",
                f"Duration of {node_name} node in milliseconds",
            )
        return self._node_histograms[node_name]
    
    def get_all_metrics(self) -> dict:
        """Get all metrics as a dictionary."""
        metrics = {
            "counters": {
                "workflow_runs_total": self.workflow_runs_total.get(),
                "workflow_runs_completed": self.workflow_runs_completed.get(),
                "workflow_runs_failed": self.workflow_runs_failed.get(),
                "workflow_runs_paused": self.workflow_runs_paused.get(),
                "node_executions_total": self.node_executions_total.get(),
                "node_failures_total": self.node_failures_total.get(),
                "validation_errors_total": self.validation_errors_total.get(),
                "trades_processed_total": self.trades_processed_total.get(),
            },
            "histograms": {
                "workflow_duration_ms": self.workflow_duration_ms.get_stats(),
                "node_duration_ms": self.node_duration_ms.get_stats(),
                "fetch_trades_duration_ms": self.fetch_trades_duration_ms.get_stats(),
            },
            "per_node": {
                name: hist.get_stats()
                for name, hist in self._node_histograms.items()
            },
            "collected_at": datetime.now(timezone.utc).isoformat(),
        }
        return metrics
    
    def reset(self) -> None:
        """Reset all metrics (for testing)."""
        self._initialized = False
        self.__init__()


# Singleton instance
metrics = MetricsRegistry()


# =============================================================================
# TIMING CONTEXT MANAGER
# =============================================================================

class Timer:
    """
    Context manager for timing operations.
    
    Usage:
        with Timer() as t:
            do_something()
        print(f"Took {t.elapsed_ms}ms")
    """
    
    def __init__(self) -> None:
        self.start_time: Optional[float] = None
        self.end_time: Optional[float] = None
    
    def __enter__(self) -> "Timer":
        self.start_time = time.perf_counter()
        return self
    
    def __exit__(self, *args) -> None:
        self.end_time = time.perf_counter()
    
    @property
    def elapsed_ms(self) -> int:
        """Get elapsed time in milliseconds."""
        if self.start_time is None or self.end_time is None:
            return 0
        return int((self.end_time - self.start_time) * 1000)


def timed_operation(histogram: Histogram):
    """
    Decorator for timing and recording operations.
    
    Usage:
        @timed_operation(metrics.fetch_trades_duration_ms)
        def fetch_trades():
            ...
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            with Timer() as t:
                result = func(*args, **kwargs)
            histogram.observe(t.elapsed_ms)
            return result
        return wrapper
    return decorator


# =============================================================================
# METRICS LOGGING (for systems without Prometheus)
# =============================================================================

def log_metrics() -> None:
    """Log all metrics as structured JSON."""
    all_metrics = metrics.get_all_metrics()
    logger.info("Metrics snapshot", extra={"metrics": all_metrics})


def record_workflow_start(run_id: str) -> None:
    """Record workflow start."""
    metrics.workflow_runs_total.inc()
    logger.info(
        "Workflow metric: started",
        extra={"run_id": run_id, "metric": "workflow_runs_total"},
    )


def record_workflow_complete(run_id: str, duration_ms: int) -> None:
    """Record workflow completion."""
    metrics.workflow_runs_completed.inc()
    metrics.workflow_duration_ms.observe(duration_ms)
    logger.info(
        "Workflow metric: completed",
        extra={
            "run_id": run_id,
            "metric": "workflow_runs_completed",
            "duration_ms": duration_ms,
        },
    )


def record_workflow_failed(run_id: str) -> None:
    """Record workflow failure."""
    metrics.workflow_runs_failed.inc()
    logger.info(
        "Workflow metric: failed",
        extra={"run_id": run_id, "metric": "workflow_runs_failed"},
    )


def record_workflow_paused(run_id: str) -> None:
    """Record workflow pause (HITL)."""
    metrics.workflow_runs_paused.inc()
    logger.info(
        "Workflow metric: paused",
        extra={"run_id": run_id, "metric": "workflow_runs_paused"},
    )


def record_node_execution(node_name: str, duration_ms: int, success: bool = True) -> None:
    """Record node execution."""
    metrics.node_executions_total.inc()
    metrics.node_duration_ms.observe(duration_ms)
    metrics.get_node_histogram(node_name).observe(duration_ms)
    
    if not success:
        metrics.node_failures_total.inc()


def record_trades_processed(count: int) -> None:
    """Record number of trades processed."""
    metrics.trades_processed_total.inc(count)


def record_validation_error() -> None:
    """Record a validation error."""
    metrics.validation_errors_total.inc()
