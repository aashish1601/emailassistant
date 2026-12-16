from dataclasses import dataclass
import os
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Application configuration loaded from environment variables and .env."""

    capgemini_api_base: str
    capgemini_api_key: str
    embedding_model: str
    embedding_dimension: int
    chat_model: str
    chat_fallback_model: str
    app_api_key: str
    index_folder: str
    excel_file_path: str
    excel_sync_interval_seconds: int
    excel_sync_batch_size: int = 50

    @classmethod
    def from_env(cls) -> "Settings":
        """Load and validate required settings from environment."""
        load_dotenv()

        api_key = os.getenv("CAPGEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("CAPGEMINI_API_KEY must be configured.")

        app_api_key = os.getenv("APP_API_KEY", "").strip()
        if not app_api_key:
            raise RuntimeError("APP_API_KEY must be configured.")

        return cls(
            capgemini_api_base=os.getenv(
                "CAPGEMINI_API_BASE",
                "https://openai.generative.engine.capgemini.com/v1",
            ).rstrip("/"),
            capgemini_api_key=api_key,
            embedding_model=os.getenv("EMBEDDING_MODEL", "text-embedding-3-small").strip()
            or "text-embedding-3-small",
            embedding_dimension=int(os.getenv("EMBEDDING_DIMENSION", "1536")),
            chat_model=os.getenv("CHAT_MODEL", "claude-haiku-4-5-20251001").strip()
            or "claude-haiku-4-5-20251001",
            chat_fallback_model=os.getenv("CHAT_FALLBACK_MODEL", "openai.gpt-4o").strip(),
            app_api_key=app_api_key,
            index_folder=os.getenv("INDEX_FOLDER", "faiss_index").strip() or "faiss_index",
            excel_file_path=os.getenv("EXCEL_FILE_PATH", "").strip(),
            excel_sync_interval_seconds=max(
                0, int(os.getenv("EXCEL_SYNC_INTERVAL_SECONDS", "15"))
            ),
        )
