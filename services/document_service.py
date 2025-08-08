import os
import base64
import tempfile
from typing import List, Optional, Union
from datetime import datetime
import bs4
import io
import time

from langchain_community.document_loaders import PyPDFLoader, WebBaseLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_core.documents import Document as LCDocument
from fastapi import UploadFile, HTTPException

from config import settings

class DocumentService:
    @staticmethod
    async def process_pdf(file: Union[UploadFile, io.IOBase], filename: str = None) -> List[LCDocument]:
        """
        Process a PDF file and return list of document chunks.
        
        Args:
            file: Either a FastAPI UploadFile or a file-like object
            filename: Optional filename (required for file-like objects)
            
        Returns:
            List of processed document chunks
        """
        temp_file_path = None
        cleanup_needed = False
        
        try:
            # Handle UploadFile
            if hasattr(file, 'filename') and hasattr(file, 'content_type'):
                filename = file.filename
                # print(f"Processing UploadFile: {filename}")
                # print(f"Content type: {file.content_type}")
                
                # Create a temporary file
                with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
                    # print(f"Created temporary file at: {tmp_file.name}")
                    content = await file.read()
                    # print(f"Read {len(content)} bytes from uploaded file")
                    tmp_file.write(content)
                    temp_file_path = tmp_file.name
                    cleanup_needed = True
            
            # Handle file-like object
            elif hasattr(file, 'read'):
                if not filename:
                    raise ValueError("Filename is required for file-like objects")
                    
                # print(f"Processing file-like object: {filename}")
                
                # If it's already a file on disk
                if hasattr(file, 'name') and os.path.exists(file.name):
                    temp_file_path = file.name
                else:
                    # Create a temporary file
                    with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
                        # print(f"Created temporary file at: {tmp_file.name}")
                        content = file.read()
                        if hasattr(content, 'decode'):  # If it's bytes
                            content = content.decode('utf-8')
                        # print(f"Read {len(content)} bytes from file-like object")
                        tmp_file.write(content.encode('utf-8') if isinstance(content, str) else content)
                        temp_file_path = tmp_file.name
                        cleanup_needed = True
            else:
                raise ValueError("Invalid file object")
            
            # print(f"Loading PDF from: {temp_file_path}")
            loader = PyPDFLoader(temp_file_path)
            documents = loader.load()
            # print(f"Successfully loaded {len(documents)} pages from PDF")
            
            # Add metadata
            for doc in documents:
                doc.metadata.update({
                    "source_type": "pdf",
                    "filename": filename,
                    "page": doc.metadata.get("page", 0),
                })
                
            # Split documents
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200
            )
            
            chunks = text_splitter.split_documents(documents)
            # print(f"Split into {len(chunks)} chunks")
            return chunks
            
        except Exception as e:
            # print(f"Error processing PDF: {str(e)}")
            raise HTTPException(
                status_code=400,
                detail=f"Failed to process PDF: {str(e)}"
            )
            
        # finally:
        #     # Clean up temporary file if we created one
        #     if cleanup_needed and temp_file_path and os.path.exists(temp_file_path):
        #         try:
        #             os.unlink(temp_file_path)
        #             # print(f"Cleaned up temporary file: {temp_file_path}")
        #         except Exception as e:
                    # print(f"Warning: Failed to clean up temporary file {temp_file_path}: {str(e)}")

    @staticmethod
    async def process_web_url(url: str) -> List[LCDocument]:
        """Process web URL and return list of document chunks."""
        try:
            loader = WebBaseLoader(
                web_paths=(url,),
                bs_kwargs=dict(
                    parse_only=bs4.SoupStrainer(
                        class_=("post-content", "post-title", "post-header", "content", "main")
                    )
                )
            )
            documents = loader.load()
            
            # Add metadata
            for doc in documents:
                doc.metadata.update({
                    "source_type": "url",
                    "url": url,
                    "timestamp": datetime.now().isoformat()
                })
            
            # Split documents
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200
            )
            
            return text_splitter.split_documents(documents)
            
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Web URL processing error: {str(e)}")

    @staticmethod
    async def process_document(file: Union[UploadFile, io.IOBase] = None, url: str = None, filename: str = None) -> List[LCDocument]:
        """
        Process either a file upload or URL.
        
        Args:
            file: Either a FastAPI UploadFile or a file-like object
            url: URL to process (if file is not provided)
            filename: Optional filename (required for file-like objects)
            
        Returns:
            List of processed document chunks
        """
        if file:
            try:
                # Handle UploadFile
                if hasattr(file, 'filename') and hasattr(file, 'read'):
                    if not file.filename.lower().endswith('.pdf'):
                        raise HTTPException(
                            status_code=400,
                            detail="Only PDF files are supported"
                        )
                    return await DocumentService.process_pdf(file)
                # Handle file-like object
                elif hasattr(file, 'read'):
                    if not filename:
                        raise HTTPException(
                            status_code=400,
                            detail="Filename is required for file-like objects"
                        )
                    if not filename.lower().endswith('.pdf'):
                        raise HTTPException(
                            status_code=400,
                            detail="Only PDF files are supported"
                        )
                    return await DocumentService.process_pdf(file, filename=filename)
                else:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid file object"
                    )
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(
                    status_code=500,
                    detail=f"Error processing document: {str(e)}"
                )
        elif url:
            return await DocumentService.process_web_url(url)
        else:
            raise HTTPException(
                status_code=400,
                detail="Either a file or URL must be provided"
            )
