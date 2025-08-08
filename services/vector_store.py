from typing import List, Optional, Dict, Any
from langchain_core.embeddings import Embeddings
from openai import AzureOpenAI
from langchain_qdrant import QdrantVectorStore
from agno.embedder.azure_openai import AzureOpenAIEmbedder
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from langchain_core.documents import Document as LCDocument
from fastapi import HTTPException
import uuid
from datetime import datetime

from config import settings

class VectorStoreService:
    """Service for managing vector store operations."""
    
    def __init__(self):
        self.client = self._init_qdrant_client()
        self.embedder = AzureOpenAIEmbedder(id=settings.AZURE_EMBEDDER_DEPLOYMENT, dimensions=3072)
        self.collection_name = settings.QDRANT_COLLECTION
        self.vector_size = 3072  # Dimension of Gemini's embeddings
        
    def _init_qdrant_client(self) -> QdrantClient:
        """Initialize and return a Qdrant client."""
        if not all([settings.QDRANT_URL, settings.QDRANT_API_KEY]):
            raise HTTPException(
                status_code=500,
                detail="Qdrant configuration is incomplete"
            )
            
        try:
            return QdrantClient(
                url=settings.QDRANT_URL,
                api_key=settings.QDRANT_API_KEY,
                timeout=60,
                port=None
            )
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to initialize Qdrant client: {str(e)}"
            )
    
    async def create_collection(self) -> bool:
        """Create a new collection if it doesn't exist."""
        try:
            collections = self.client.get_collections()
            collection_names = [collection.name for collection in collections.collections]
            
            if self.collection_name not in collection_names:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(
                        size=self.vector_size,
                        distance=Distance.COSINE
                    )
                )
                return True
            return False
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create collection: {str(e)}"
            )
    
    async def add_documents(
        self, 
        documents: List[LCDocument],
        doc_metadata: Optional[Dict[str, Any]] = None
    ) -> List[str]:
        """
        Add documents to the vector store.
        
        Args:
            documents: List of document objects
            doc_metadata: Additional metadata to store with the documents. Should include:
                         - doc_id: Unique document ID
                         - client_name: Client identifier
                         - period: Period in 'YYYY-MM' format
                         - filename: Original filename
                         - Any other document metadata
            
        Returns:
            List of IDs of the added document chunks
        """
        if not documents:
            return []
            
        # Ensure collection exists
        collections = self.client.get_collections()
        collection_names = [collection.name for collection in collections.collections]
        
        if self.collection_name not in collection_names:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=self.vector_size,
                    distance=Distance.COSINE
                )
            )
        
        # Prepare points for batch upload
        points = []
        doc_ids = []
        
        # Extract common metadata from doc_metadata if provided
        common_metadata = {
            'doc_id': doc_metadata.get('doc_id') if doc_metadata else None,
            'client_name': doc_metadata.get('client_name') if doc_metadata else None,
            'period': doc_metadata.get('period') if doc_metadata else None,
            'filename': doc_metadata.get('filename') if doc_metadata else None,
            'source_type': doc_metadata.get('source_type', 'pdf') if doc_metadata else 'pdf',
            'uploaded_at': datetime.utcnow().isoformat()
        } if doc_metadata else {}
        
        for i, doc in enumerate(documents):
            try:
                # Generate a unique ID for this chunk
                chunk_id = str(uuid.uuid4())
                doc_ids.append(chunk_id)
                
                # Get the embedding for the document content (asynchronous call)
                embedding = self.embedder.get_embedding(doc.page_content)
                if not embedding:
                    continue
                
                # Prepare metadata - combine document metadata with common metadata
                # Document metadata from LangChain takes precedence over common metadata
                metadata = {
                    **common_metadata,  # Common metadata from doc_metadata
                    **doc.metadata,     # Document-specific metadata
                    "text": doc.page_content,
                    "chunk_id": chunk_id,
                    "chunk_index": i,
                    "content_length": len(doc.page_content)
                }
                
                # Create a point for Qdrant
                point = PointStruct(
                    id=chunk_id,
                    vector=embedding,
                    payload=metadata
                )
                points.append(point)
                
            except Exception as e:
                # print(f"Error processing document chunk {i}: {str(e)}")
                continue
        
        # Upload points to Qdrant
        if points:
            try:
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=points
                )
                return doc_ids
            except Exception as e:
                # print(f"Error uploading documents to Qdrant: {str(e)}")
                return []
        
        return []

    async def get_document_by_id(
        self, 
        doc_id: str
    ) -> List[Dict[str, Any]]:
        """
        Retrieve all chunks of a document by its ID without vector search.
        
        Args:
            doc_id: The document ID to filter by
            
        Returns:
            List of document chunks with their metadata
        """
        try:
            # print(f"\n[DEBUG] ===== Retrieving document by ID =====")
            # print(f"[DEBUG] doc_id: {doc_id}")
            
            # Create filter for exact doc_id match
            filter_condition = {
                "must": [
                    {
                        "key": "doc_id",
                        "match": {"value": doc_id}
                    }
                ]
            }
            
            # print(f"[DEBUG] Filter condition: {filter_condition}")
            # print(f"[DEBUG] Collection name: {self.collection_name}")
        
            # Scroll through all points matching the filter
            # # print("[DEBUG] Executing Qdrant scroll...")
            points, _ = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=filter_condition,
                with_payload=True,
                with_vectors=False,
                limit=1000  # Adjust based on expected maximum chunks per document
            )
            
            # print(f"[DEBUG] Found {len(points)} chunks for doc_id: {doc_id}")
            
            # Format results
            results = []
            for i, point in enumerate(points):
                # print(f"\n[DEBUG] --- Chunk {i+1} ---")
                # print(f"[DEBUG] Point ID: {point.id}")
                # print(f"[DEBUG] Payload keys: {list(point.payload.keys()) if point.payload else 'No payload'}")
                
                if point.payload:
                    result = {
                        "page_content": point.payload.get("text", ""),
                        "metadata": {
                            **point.payload,
                            "id": str(point.id)
                        }
                    }
                    results.append(result)
            
            # print(f"\n[DEBUG] ===== Document Retrieval Summary =====")
            # print(f"[DEBUG] Total chunks found: {len(results)}")
            # # print("[DEBUG] ===================================\n")
            
            return results
                
        except Exception as e:
            # print(f"\n[ERROR] ===== Error in get_document_by_id =====")
            # print(f"[ERROR] Error: {str(e)}")
            import traceback
            # print(f"[ERROR] Traceback: {traceback.format_exc()}")
            # # print("[ERROR] ===================================\n")
            return []
    
    # async def similarity_search(
    #     self, 
    #     query: str, 
    #     k: int = 5, 
    #     score_threshold: float = 0.5,
    #     doc_id: Optional[str] = None
    # ) -> List[Dict[str, Any]]:
    #     """
    #     Search for similar documents in the vector store.
        
    #     Args:
    #         query: The query string
    #         k: Number of results to return
    #         score_threshold: Minimum similarity score (0-1)
    #         doc_id: Optional document ID to filter by
            
    #     Returns:
    #         List of matching documents with scores and metadata
    #     """
    #     try:
    #         # print(f"\n[DEBUG] ===== Starting similarity search =====")
    #         # print(f"[DEBUG] Query: {query}")
    #         # print(f"[DEBUG] doc_id filter: {doc_id}")
    #         # print(f"[DEBUG] k: {k}, score_threshold: {score_threshold}")
            
    #         # Get the query embedding
    #         # # print("[DEBUG] Generating query embedding...")
    #         query_embedding = await self.embedder.aembed_query(query)
    #         # print(f"[DEBUG] Query embedding generated, length: {len(query_embedding) if query_embedding else 0}")
            
    #         # Prepare filter
    #         filter_condition = {
    #             "must": [
    #                 {
    #                     "key": "doc_id",
    #                     "match": {"value": doc_id}
    #                 }
    #             ]
    #         } if doc_id else None
            
    #         # print(f"[DEBUG] Filter condition: {filter_condition}")
    #         # print(f"[DEBUG] Collection name: {self.collection_name}")
        
    #         # Search in Qdrant
    #         # # print("[DEBUG] Executing Qdrant search...")
    #         search_result = self.client.search(
    #             collection_name=self.collection_name,
    #             query_vector=query_embedding,
    #             limit=k,
    #             score_threshold=score_threshold,
    #             query_filter=filter_condition
    #         )
            
    #         # print(f"[DEBUG] Search complete. Found {len(search_result)} results")
            
    #         # Format results
    #         results = []
    #         for i, hit in enumerate(search_result):
    #             # print(f"\n[DEBUG] --- Result {i+1} ---")
    #             # print(f"[DEBUG] Hit ID: {hit.id}")
    #             # print(f"[DEBUG] Score: {hit.score}")
    #             # print(f"[DEBUG] Payload keys: {list(hit.payload.keys()) if hit.payload else 'No payload'}")
                
    #             # Print doc_id from payload if it exists
    #             # if hit.payload and 'doc_id' in hit.payload:
    #                 # print(f"[DEBUG] doc_id in payload: {hit.payload['doc_id']}")
                
    #             result = {
    #                 "page_content": hit.payload.get("text", ""),
    #                 "metadata": {
    #                     **hit.payload,
    #                     "score": hit.score,
    #                     "id": hit.id
    #                 }
    #             }
    #             results.append(result)
            
    #         # print(f"\n[DEBUG] ===== Search Summary =====")
    #         # print(f"[DEBUG] Total results found: {len(results)}")
    #         # if results:
    #             # print(f"[DEBUG] Score range: {min(r['metadata']['score'] for r in results):.4f} - {max(r['metadata']['score'] for r in results):.4f}")
    #         # # print("[DEBUG] ===========================\n")
            
    #         return results
            
    #     except Exception as e:
    #         # print(f"\n[ERROR] ===== Error in similarity search =====")
    #         # print(f"[ERROR] Error: {str(e)}")
    #         import traceback
    #         # print(f"[ERROR] Traceback: {traceback.format_exc()}")
    #         # # print("[ERROR] ===================================\n")
    #         return []
    
    async def find_documents(
        self,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 1,
        with_vectors: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Find documents based on metadata filters.
        
        Args:
            filters: Dictionary containing filter conditions (e.g., {"must": [{"key": "client_name", "match": {"value": "Agro Technology"}}]})
            limit: Maximum number of results to return
            with_vectors: Whether to include vector data in the response
            
        Returns:
            First matching document or None if not found
        """
        try:
            # If no filters provided, return None
            if not filters:
                return None
                
            # print(f"[DEBUG] ===== Finding documents with filters =====")
            # print(f"[DEBUG] Filters: {filters}")
            # print(f"[DEBUG] Collection: {self.collection_name}")
            
            # Search with the provided filters
            points, _ = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=filters,
                limit=limit,
                with_vectors=False,
                with_payload=True
            )
            
            # print(f"[DEBUG] Found {len(points)} matching documents")
            
            # Return the first matching document if any
            if points:
                point = points[0]  # Get the first match
                return {
                    "id": str(point.id),
                    "payload": point.payload,
                    "vector": point.vector if with_vectors else None
                }
                
            return None
            
        except Exception as e:
            # print(f"[ERROR] Error in find_documents: {str(e)}")
            import traceback
            # print(f"[ERROR] Traceback: {traceback.format_exc()}")
            return None

    async def delete_collection(self) -> bool:
        """Delete the collection."""
        try:
            self.client.delete_collection(collection_name=self.collection_name)
            return True
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to delete collection: {str(e)}"
            )
    
    async def health_check(self) -> bool:
        """Check if the vector store is healthy."""
        try:
            self.client.get_collections()
            return True
        except Exception:
            return False

        except Exception:
            return False
