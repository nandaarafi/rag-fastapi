from fastapi import APIRouter, HTTPException, status, BackgroundTasks
from typing import List, Optional
import boto3
from urllib.parse import urlparse
import tempfile
import os
from services.document_service import DocumentService
from services.vector_store import VectorStoreService
import logging
from pydantic import BaseModel, Field, validator
from datetime import datetime, date
import re
from config import settings
import uuid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/from-s3", tags=["S3 Document Processing"])
document_service = DocumentService()
vector_store = VectorStoreService()

# Pydantic model for request/response
class S3ProcessRequest(BaseModel):
    s3_url: str
    client_name: str = Field(..., description="Name of the client (e.g., 'Agro Technology')")
    period: str = Field(..., description="Period in 'YYYY-MM' format (e.g., '2024-06')")
    metadata: Optional[dict] = None

    @validator('period')
    def validate_period_format(cls, v):
        if not re.match(r'^\d{4}-\d{2}$', v):
            raise ValueError("Period must be in 'YYYY-MM' format")
        try:
            year, month = map(int, v.split('-'))
            if not (1 <= month <= 12):
                raise ValueError("Month must be between 01 and 12")
            # Validate it's a valid date
            date(year=year, month=month, day=1)
        except ValueError as e:
            raise ValueError(f"Invalid period: {str(e)}")
        return v

class S3ProcessResponse(BaseModel):
    status: str
    message: Optional[str]
    document_id: Optional[str]
    filename: str
    client_name: str
    period: str
    processed_at: datetime
    metadata: Optional[dict] = None

# Initialize S3 client
def get_s3_client():
    return boto3.client(
        's3',
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name='ap-southeast-3'
    )

@router.post("/", response_model=S3ProcessResponse)
async def process_s3_document(
    request: S3ProcessRequest,
    background_tasks: BackgroundTasks
):
    """
    Process a document from S3 URL with deduplication.
    
    - Downloads the file from S3
    - Checks for existing documents with same client_name and period
    - Processes the document if not a duplicate
    - Returns processing status and document metadata
    """
    # Validate period format first
    try:
        year, month = map(int, request.period.split('-'))
        datetime(year=year, month=month, day=1)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": f"Invalid period format. Use 'YYYY-MM' format: {str(e)}",
                "client_name": request.client_name,
                "period": request.period
            }
        )
    
    # Parse S3 URL and validate
    parsed_url = urlparse(request.s3_url)
    if parsed_url.scheme != 's3':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": "Invalid S3 URL. Must start with 's3://'",
                "client_name": request.client_name,
                "period": request.period
            }
        )
    
    bucket_name = parsed_url.netloc
    key = parsed_url.path.lstrip('/')
    filename = os.path.basename(key)
    
    # Validate file extension
    if not filename.lower().endswith('.pdf'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": "Only PDF files are supported",
                "filename": filename,
                "client_name": request.client_name,
                "period": request.period
            }
        )
    
    try:
        # Check for existing document with same client_name and period
        existing_doc = await vector_store.find_documents(
            filters={
                "must": [
                    {"key": "client_name", "match": {"value": request.client_name}},
                    {"key": "period", "match": {"value": request.period}}
                ]
            }
        )
        
        if existing_doc:
            logger.info(f"Document already exists for client {request.client_name} and period {request.period}")
            return S3ProcessResponse(
                status="duplicate",
                message="Document with same client and period already exists",
                document_id=existing_doc.get("payload", {}).get("doc_id", ""),
                client_name=request.client_name,
                filename=filename,
                period=request.period,
                processed_at=datetime.utcnow(),
                metadata=existing_doc.get("payload", {})
            )
        
        # Download file to temp location
        s3 = get_s3_client()
        temp_file = None
        
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as temp_file:
                try:
                    s3.download_fileobj(bucket_name, key, temp_file)
                    temp_file_path = temp_file.name
                except Exception as e:
                    logger.error(f"Error downloading file from S3: {str(e)}", exc_info=True)
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail={
                            "status": "error",
                            "message": f"Error downloading file from S3: {str(e)}",
                            "filename": filename,
                            "client_name": request.client_name,
                            "period": request.period
                        }
                    )
            
            # Process the downloaded file
            try:
                # Process the document with the filename from S3
                document = await document_service.process_document(
                    file=temp_file,
                    filename=filename  # Pass the filename from S3
                )
                
                # Generate a document ID
                document_id = str(uuid.uuid4())
                
                # Prepare metadata
                metadata = {
                    "doc_id": document_id,
                    "filename": filename,
                    "client_name": request.client_name,
                    "period": request.period,
                    "uploaded_at": datetime.utcnow().isoformat(),
                    "file_size": os.path.getsize(temp_file_path),
                    "source_type": "s3_pdf"
                }
                
                # Add to vector store
                await vector_store.add_documents(
                    documents=document,
                    doc_metadata=metadata
                )
                
                return S3ProcessResponse(
                    status="success",
                    message="Document processed successfully",
                    document_id=document_id,  # Include the document_id in the response
                    filename=filename,
                    client_name=request.client_name,
                    period=request.period,
                    processed_at=datetime.utcnow(),
                    metadata=metadata
                )
                    
            except Exception as e:
                logger.error(f"Error processing document: {str(e)}", exc_info=True)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail={
                        "status": "error",
                        "message": f"Error processing document: {str(e)}",
                        "filename": filename,
                        "client_name": request.client_name,
                        "period": request.period
                    }
                )
                
        finally:
            # Clean up temp file
            if temp_file and os.path.exists(temp_file_path):
                try:
                    os.unlink(temp_file_path)
                except Exception as e:
                    logger.error(f"Error cleaning up temp file: {str(e)}", exc_info=True)
    
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "status": "error",
                "message": f"An unexpected error occurred: {str(e)}",
                "client_name": request.client_name if 'request' in locals() else "",
                "period": request.period if 'request' in locals() else ""
            }
        )