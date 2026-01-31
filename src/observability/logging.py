"""
Structured logging for workflow observability.

Provides JSON-formatted logs with correlation IDs (run_id, node) for
easy aggregation and analysis.
"""

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, Optional
from contextvars import ContextVar

# Context variables for correlation
_run_id: ContextVar[Optional[str]] = ContextVar("run_id", default=None)
_node_name: ContextVar[Optional[str]] = ContextVar("node_name", default=None)


def set_context(run_id: Optional[str] = None, node_name: Optional[str] = None) -> None:
    """Set correlation context for structured logging."""
    if run_id is not None:
        _run_id.set(run_id)
    if node_name is not None:
        _node_name.set(node_name)


def clear_context() -> None:
    """Clear logging context."""
    _run_id.set(None)
    _node_name.set(None)


class StructuredFormatter(logging.Formatter):
    """
    JSON formatter for structured logging.
    
    Output format:
    {
        "timestamp": "2024-01-15T10:30:00.000Z",
        "level": "INFO",
        "logger": "orchestrator.workflow",
        "message": "Node completed",
        "run_id": "abc-123",
        "node": "fetch_trades",
        "latency_ms": 45,
        ...extra fields
    }
    """
    
    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        
        # Add correlation context
        run_id = _run_id.get()
        node_name = _node_name.get()
        if run_id:
            log_data["run_id"] = run_id
        if node_name:
            log_data["node"] = node_name
        
        # Add extra fields from record
        if hasattr(record, "extra"):
            log_data.update(record.extra)
        
        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        
        return json.dumps(log_data)


class StructuredLoggerAdapter(logging.LoggerAdapter):
    """Logger adapter that handles extra fields."""
    
    def process(self, msg: str, kwargs: dict) -> tuple[str, dict]:
        # Merge extra fields
        extra = kwargs.get("extra", {})
        if self.extra:
            extra.update(self.extra)
        kwargs["extra"] = {"extra": extra}
        return msg, kwargs


def get_logger(name: str) -> StructuredLoggerAdapter:
    """
    Get a structured logger instance.
    
    Usage:
        logger = get_logger("orchestrator.workflow")
        logger.info("Node started", extra={"node": "fetch_trades"})
    """
    logger = logging.getLogger(name)
    return StructuredLoggerAdapter(logger, {})


def configure_logging(
    level: str = "INFO",
    json_output: bool = True,
) -> None:
    """
    Configure structured logging for the application.
    
    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR)
        json_output: If True, output JSON; otherwise use standard format
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper()))
    
    # Remove existing handlers
    root_logger.handlers.clear()
    
    # Create handler
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(getattr(logging, level.upper()))
    
    if json_output:
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        ))
    
    root_logger.addHandler(handler)


# =============================================================================
# CONVENIENCE FUNCTIONS FOR WORKFLOW LOGGING
# =============================================================================

def log_node_start(logger: StructuredLoggerAdapter, node_name: str, run_id: str) -> None:
    """Log node start with context."""
    set_context(run_id=run_id, node_name=node_name)
    logger.info("Node started", extra={"event": "node_started"})


def log_node_complete(
    logger: StructuredLoggerAdapter,
    node_name: str,
    run_id: str,
    latency_ms: int,
    **extra: Any,
) -> None:
    """Log node completion with latency."""
    set_context(run_id=run_id, node_name=node_name)
    logger.info(
        "Node completed",
        extra={"event": "node_completed", "latency_ms": latency_ms, **extra},
    )


def log_node_error(
    logger: StructuredLoggerAdapter,
    node_name: str,
    run_id: str,
    error: str,
    **extra: Any,
) -> None:
    """Log node error."""
    set_context(run_id=run_id, node_name=node_name)
    logger.error(
        "Node failed",
        extra={"event": "node_failed", "error": error, **extra},
    )


def log_workflow_start(logger: StructuredLoggerAdapter, run_id: str) -> None:
    """Log workflow start."""
    set_context(run_id=run_id, node_name=None)
    logger.info("Workflow started", extra={"event": "workflow_started"})


def log_workflow_complete(
    logger: StructuredLoggerAdapter,
    run_id: str,
    status: str,
    total_latency_ms: int,
) -> None:
    """Log workflow completion."""
    set_context(run_id=run_id, node_name=None)
    logger.info(
        "Workflow completed",
        extra={
            "event": "workflow_completed",
            "status": status,
            "total_latency_ms": total_latency_ms,
        },
    )
