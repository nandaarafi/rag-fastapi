from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional, List

class Settings(BaseSettings):
    ENV             :str
    ROOT_PATH       :str
    
    AZURE_EMBEDDER_OPENAI_ENDPOINT: str
    AZURE_EMBEDDER_DEPLOYMENT: str

    AZURE_OPENAI_API_KEY: str
    AZURE_OPENAI_ENDPOINT: str
    AZURE_OPENAI_DEPLOYMENT: str
    
    AWS_ACCESS_KEY_ID: str
    AWS_SECRET_ACCESS_KEY: str

    QDRANT_URL: str
    QDRANT_API_KEY: str
    QDRANT_COLLECTION: str
    
    ENABLE_WEB_SEARCH: bool = False
    EXA_API_KEY: Optional[str] = None
    SEARCH_DOMAINS: List[str] = ["arxiv.org", "wikipedia.org", "github.com", "medium.com"]
    
    model_config = SettingsConfigDict(
        env_file = ".env"
    )

settings = Settings()
