"""
FastAPI application for the LLM Orchestrator.

Run with: uvicorn src.api.app:app --reload
"""

import logging
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import router as runs_router
from src.persistence.database import get_connection, init_schema


def configure_logging():
    """Configure logging for the application."""
    # Set up root logger
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    
    # Set levels for our loggers
    logging.getLogger("orchestrator").setLevel(logging.INFO)
    logging.getLogger("orchestrator.workflow").setLevel(logging.INFO)
    logging.getLogger("orchestrator.llm").setLevel(logging.INFO)
    
    # Reduce noise from other libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


# Initialize database on startup
def init_db():
    conn = get_connection()
    init_schema(conn)
    conn.close()


# Create FastAPI app
app = FastAPI(
    title="LLM Orchestrator",
    description="Stateful workflow engine for LLM-powered pipelines",
    version="0.1.0",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(runs_router)


@app.on_event("startup")
async def startup_event():
    """Initialize logging and database on startup."""
    configure_logging()
    init_db()
    logging.getLogger("orchestrator").info("LLM Orchestrator started")


@app.get("/")
async def root():
    """Health check endpoint."""
    return {
        "service": "llm-orchestrator",
        "status": "healthy",
        "version": "0.1.0",
    }


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.get("/metrics")
async def get_metrics():
    """
    Get application metrics.
    
    Returns counters and histograms for workflow execution.
    """
    from src.observability.metrics import metrics
    return metrics.get_all_metrics()
