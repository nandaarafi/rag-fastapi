from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, HttpUrl, Field
from datetime import datetime

class DocumentBase(BaseModel):
    source_type: str  # 'pdf' or 'url'
    source_name: str  # file name or URL
    metadata: Dict[str, Any] = {}

class Document(DocumentBase):
    id: str
    created_at: datetime
    
    class Config:
        from_attributes = True

class QueryRequest(BaseModel):
    query: str
    doc_id: Optional[str] = None
    use_web_search: bool = False
    force_web_search: bool = False
    similarity_threshold: float = Field(0.7, ge=0.0, le=1.0)

class QueryResponse(BaseModel):
    response: str
    sources: List[Dict[str, Any]] = []
    used_web_search: bool = False
    rewritten_query: Optional[str] = None

class HealthCheck(BaseModel):
    status: str
    version: str
    qdrant_connected: bool
    gemini_configured: bool
