import asyncio
import uuid
import logging
from datetime import datetime
from typing import List, Dict, Optional
from fastapi import APIRouter, UploadFile, File, HTTPException, status, Form
from pydantic import BaseModel, Field, validator
from services.document_service import DocumentService
from services.vector_store import VectorStoreService
import re

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/upload", tags=["Upload Document to Knowledge Base"])
document_service = DocumentService()
vector_store = VectorStoreService()

# Constants
MAX_CONCURRENT_UPLOADS = 5  # Adjust based on your server capacity

class FileUploadRequest(BaseModel):
    client_name: str = Field(..., description="Client identifier (e.g., 'client_123')")
    period: str = Field(..., description="Period in 'YYYY-MM' format (e.g., '2024-06')")
    files: List[UploadFile]

    @validator('period')
    def validate_period_format(cls, v):
        if not re.match(r'^\d{4}-\d{2}$', v):
            raise ValueError("Period must be in 'YYYY-MM' format")
        try:
            year, month = map(int, v.split('-'))
            if not (1 <= month <= 12):
                raise ValueError("Month must be between 01 and 12")
        except ValueError as e:
            raise ValueError(f"Invalid period: {str(e)}")
        return v

class FileUploadResponse(BaseModel):
    status: str
    message: str
    document_id: str
    filename: str
    client_name: str
    period: str
    processed_at: datetime
    metadata: Optional[dict] = None

@router.post("/", response_model=List[FileUploadResponse])
async def upload_documents(
    client_name: str = Form(...),
    period: str = Form(...),
    files: List[UploadFile] = File(...)
):
    """
    Upload multiple PDF documents to the knowledge base with deduplication.
    
    Args:
        client_name: Unique identifier for the client
        period: Period in 'YYYY-MM' format (e.g., '2024-06')
        files: List of PDF files to upload
        
    Returns:
        List of processing results for each file
    """
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": "No files provided",
                "client_name": client_name,
                "period": period
            }
        )
    
    # Validate period format
    try:
        year, month = map(int, period.split('-'))
        datetime(year=year, month=month, day=1)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": f"Invalid period format. Use 'YYYY-MM' format: {str(e)}",
                "client_name": client_name,
                "period": period
            }
        )
    
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_UPLOADS)
    
    async def process_single_file(file: UploadFile) -> FileUploadResponse:
        """Process a single file with semaphore to limit concurrency."""
        async with semaphore:
            try:
                # Validate file type
                if not file.filename.lower().endswith('.pdf'):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={
                            "status": "error",
                            "message": f"Only PDF files are supported: {file.filename}",
                            "filename": file.filename,
                            "client_name": client_name,
                            "period": period
                        }
                    )
                
                # Check for existing document with same client_name and period
                existing_doc = await vector_store.find_documents(
                    filters={
                        "must": [
                            {"key": "client_name", "match": {"value": client_name}},
                            {"key": "period", "match": {"value": period}},
                            {"key": "filename", "match": {"value": file.filename}}
                        ]
                    }
                )
                
                if existing_doc:
                    logger.info(f"Document {file.filename} already exists for client {client_name} and period {period}")
                    return FileUploadResponse(
                        status="duplicate",
                        message=f"Document with same name already exists for this period",
                        document_id=existing_doc.get("payload", {}).get("doc_id", ""),
                        filename=file.filename,
                        client_name=client_name,
                        period=period,
                        processed_at=datetime.utcnow(),
                        metadata=existing_doc.get("payload", {})
                    )
                
                # Process the PDF file
                try:
                    docs = await document_service.process_pdf(file)
                except Exception as e:
                    logger.error(f"Error processing PDF {file.filename}: {str(e)}", exc_info=True)
                    return FileUploadResponse(
                        status="error",
                        message=f"Error processing PDF: {str(e)}",
                        document_id="",
                        filename=file.filename,
                        client_name=client_name,
                        period=period,
                        processed_at=datetime.utcnow()
                    )
                
                doc_id = str(uuid.uuid4())
                
                # Prepare metadata
                metadata = {
                    "doc_id": doc_id,
                    "filename": file.filename,
                    "client_name": client_name,
                    "period": period,
                    "uploaded_at": datetime.utcnow().isoformat(),
                    "file_size": file.size,
                    "source_type": "pdf"
                }
                
                # Add to vector store
                try:
                    chunk_ids = await vector_store.add_documents(
                        docs,
                        doc_metadata=metadata
                    )
                    
                    # Update metadata with chunk information
                    metadata.update({
                        "chunk_ids": chunk_ids,
                        "chunk_count": len(chunk_ids)
                    })
                    
                    return FileUploadResponse(
                        status="success",
                        message="Document processed successfully",
                        document_id=doc_id,
                        filename=file.filename,
                        client_name=client_name,
                        period=period,
                        processed_at=datetime.utcnow(),
                        metadata=metadata
                    )
                    
                except Exception as e:
                    logger.error(f"Error adding document to vector store: {str(e)}", exc_info=True)
                    return FileUploadResponse(
                        status="error",
                        message=f"Error storing document: {str(e)}",
                        document_id=doc_id,
                        filename=file.filename,
                        client_name=client_name,
                        period=period,
                        processed_at=datetime.utcnow()
                    )
                
            except Exception as e:
                logger.error(f"Unexpected error processing {file.filename}: {str(e)}", exc_info=True)
                return FileUploadResponse(
                    status="error",
                    message=f"Unexpected error: {str(e)}",
                    document_id="",
                    filename=file.filename,
                    client_name=client_name,
                    period=period,
                    processed_at=datetime.utcnow()
                )
    
    # Process all files concurrently
    tasks = [process_single_file(file) for file in files]
    return await asyncio.gather(*tasks, return_exceptions=False)