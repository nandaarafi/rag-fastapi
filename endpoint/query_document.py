from fastapi import APIRouter, HTTPException, status
from typing import Optional
from schemas import QueryRequest, QueryResponse
from services.vector_store import VectorStoreService
from services.agents import AgentService
from config import settings
import re

router = APIRouter(prefix="/query", tags=["query"])
vector_store = VectorStoreService()
agent_service = AgentService()

@router.post("/", response_model=QueryResponse)
async def query_knowledge_base(request: QueryRequest):
    """Query the knowledge base with a question."""
    try:
        # print(f"[DEBUG] Received query: {request.query}")
        # print(f"[DEBUG] doc_id: {request.doc_id}")
        
        # Rewrite the query for better search
        # rewritten_query = await agent_service.rewrite_query(request.query)
        # # print(f"[DEBUG] Rewritten query: {rewritten_query}")
        rewritten_query = request.query
        # Search for relevant documents
        context = ""
        chat_id = ""
        sources = []
        used_web_search = False
        
        if not request.force_web_search:
            # Try document search first
            # print(f"[DEBUG] Performing similarity search with doc_id: {request.doc_id}")
            search_results = await vector_store.get_document_by_id(
                doc_id=request.doc_id  # Pass doc_id to filter results
            )
            # print(f"[DEBUG] Found {len(search_results)} search results")
            
            if search_results:
                context = "\n\n".join([doc["page_content"] for doc in search_results])
                sources = [{
                    "content": doc["page_content"], 
                    "metadata": doc["metadata"]
                } for doc in search_results]
                # print(f"[DEBUG] Context length: {len(context)} characters")
        
        # Use web search if no documents found or forced
        if (not context or request.force_web_search) and settings.ENABLE_WEB_SEARCH:
            # print("[DEBUG] No context found, trying web search")
            try:
                web_results = await agent_service.search_web(rewritten_query)
                context = f"Web Search Results:\n{web_results}"
                used_web_search = True
                # print("[DEBUG] Web search successful")
            except Exception as e:
                # print(f"[ERROR] Web search failed: {str(e)}")
                if not context:  # Only raise if we have no other context
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=f"Web search failed: {str(e)}"
                    )
        
        # print(f"[DEBUG] Final context: {context[:200]}..." if context else "[DEBUG] No context available")
        
        # Generate response using the RAG agent
        response = await agent_service.generate_response(
            query=request.query,
            context=context,
            use_web_search=used_web_search
        )
        
        # print(f"[DEBUG] Generated response: {response[:200]}...")
        # print("[OUTPUT]", response)
        cleaned_response = response.replace("```html", "").replace("```", "").strip()
        # print("[OUTPUT]", cleaned_response)
        response = agent_service.markdown_to_html(cleaned_response)
        clean_html = re.sub(r'\\"', '"', response)

        return {
            "response": clean_html,
        }
        
    except HTTPException:
        raise
    except Exception as e:
        # print(f"[ERROR] Error in query_knowledge_base: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process query: {str(e)}"
        )