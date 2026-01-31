"""
FastAPI application for the LLM Orchestrator.

Run with: uvicorn src.api.app:app --reload
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import router as runs_router
from src.persistence.database import get_connection, init_schema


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
    """Initialize database on startup."""
    init_db()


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
