from dataclasses import dataclass
from functools import lru_cache

from app.config import Settings
from app.services.capgemini_client import CapgeminiClient
from app.services.excel_sync import ExcelSyncService
from app.services.rag_service import RagService
from app.services.vector_store import EmailVectorStore


@dataclass
class AppContainer:
    """Application-wide service container."""

    settings: Settings
    capgemini_client: CapgeminiClient
    vector_store: EmailVectorStore
    excel_sync: ExcelSyncService
    rag_service: RagService


@lru_cache(maxsize=1)
def get_container() -> AppContainer:
    """Create and cache the singleton service container."""
    settings = Settings.from_env()
    client = CapgeminiClient(
        api_base=settings.capgemini_api_base,
        api_key=settings.capgemini_api_key,
        embedding_model=settings.embedding_model,
        embedding_dimension=settings.embedding_dimension,
        chat_model=settings.chat_model,
        chat_fallback_model=settings.chat_fallback_model,
    )
    vector_store = EmailVectorStore(
        index_folder=settings.index_folder,
        dimension=settings.embedding_dimension,
        client=client,
    )
    excel_sync = ExcelSyncService(
        excel_file_path=settings.excel_file_path,
        vector_store=vector_store,
        interval_seconds=settings.excel_sync_interval_seconds,
        batch_size=settings.excel_sync_batch_size,
    )
    rag_service = RagService(
        vector_store=vector_store,
        excel_sync=excel_sync,
        client=client,
    )
    return AppContainer(
        settings=settings,
        capgemini_client=client,
        vector_store=vector_store,
        excel_sync=excel_sync,
        rag_service=rag_service,
    )


def get_settings() -> Settings:
    return get_container().settings


def get_vector_store() -> EmailVectorStore:
    return get_container().vector_store


def get_excel_sync() -> ExcelSyncService:
    return get_container().excel_sync


def get_rag_service() -> RagService:
    return get_container().rag_service
