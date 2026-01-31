"""Application configuration using pydantic-settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path


class Settings(BaseSettings):
    """Application settings."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False
    )
    
    # API Keys
    openai_api_key: str
    llama_cloud_api_key: str = ""
    # anthropic_api_key: str = "" # Not used
    
    # Paths
    upload_dir: Path = Path("./data/uploads")
    session_db_path: Path = Path("./data/sessions.db")
    
    # Limits
    max_file_size_mb: int = 50
    max_context_files: int = 10
    
    # Server
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    streamlit_port: int = 8501
    
    # LangChain
    langchain_verbose: bool = True
    langchain_tracing: bool = False
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Create directories if they don't exist
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.session_db_path.parent.mkdir(parents=True, exist_ok=True)


# Global settings instance
settings = Settings()
