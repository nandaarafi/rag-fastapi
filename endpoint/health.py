from fastapi import APIRouter
from schemas import HealthCheck
from services.vector_store import VectorStoreService

router = APIRouter()
vector_store = VectorStoreService()

@router.get("/health", response_model=HealthCheck)
async def health_check():
    """Check the health of the service."""
    return {
        "status": "ok",
        "version": "1.0.0",
        "qdrant_connected": await vector_store.health_check(),
    }
