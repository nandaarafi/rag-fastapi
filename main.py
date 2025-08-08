from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from config import settings
from dotenv import load_dotenv

from helper.firebase_module import DB_FB

# Import routers
from endpoint.health import router as health_router
from endpoint.file_upload import router as file_upload_router
from endpoint.query_document import router as query_document_router
from endpoint.file_s3 import router as file_s3_router

allowed_origins = DB_FB.collection("settings") \
                       .document("FastAPI") \
                       .get()

# Initialize FastAPI app
app = FastAPI(
    title="RAG Summarizer API",
    description="FastAPI RAG with summarizer financial documents",
    version="1.0.0",
    root_path = settings.ROOT_PATH,
    root_path_in_servers = False,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins = allowed_origins.get("allowedOriginAll"),
    allow_methods = ["GET", "POST", "OPTIONS"],
    allow_headers = ["*"],
)

# Include routers
app.include_router(health_router)
app.include_router(file_upload_router)
app.include_router(query_document_router)
app.include_router(file_s3_router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)