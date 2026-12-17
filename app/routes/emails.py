from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from app.dependencies import get_excel_sync, get_vector_store
from app.schemas import Email
from app.security import require_api_key
from app.services.excel_sync import ExcelSyncService
from app.services.vector_store import EmailVectorStore

router = APIRouter()
PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@router.get("/")
def home(vector_store: EmailVectorStore = Depends(get_vector_store)) -> dict:
    """Return service status and current indexed email count."""
    return {
        "message": "SmartMail AI Backend Running",
        "indexed_emails": vector_store.total_indexed,
    }


@router.get("/ui", include_in_schema=False)
def redirect_ui() -> RedirectResponse:
    """Redirect /ui to /ui/ so relative Vite asset URLs resolve cleanly."""
    return RedirectResponse(url="/ui/", status_code=307)


@router.get("/ui/", include_in_schema=False)
def serve_ui() -> FileResponse:
    """Serve the built React SmartMail AI UI without stale caching."""
    dist_index = FRONTEND_DIST / "index.html"
    if not dist_index.is_file():
        raise HTTPException(
            status_code=404,
            detail="Frontend build not found. Run 'npm run build' inside frontend/.",
        )
    return FileResponse(
        dist_index,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@router.post("/ingest-emails", dependencies=[Depends(require_api_key)])
def ingest_emails(
    emails: list[Email],
    vector_store: EmailVectorStore = Depends(get_vector_store),
) -> dict:
    """Deduplicate, embed, and index incoming email records into FAISS."""
    return vector_store.ingest_emails(emails)


@router.post("/sync-excel", dependencies=[Depends(require_api_key)])
def sync_excel_endpoint(
    excel_sync: ExcelSyncService = Depends(get_excel_sync),
) -> dict:
    """Trigger an incremental sync from the configured Excel file."""
    return excel_sync.sync_if_changed()


@router.get("/emails", dependencies=[Depends(require_api_key)])
def get_emails(
    vector_store: EmailVectorStore = Depends(get_vector_store),
    excel_sync: ExcelSyncService = Depends(get_excel_sync),
) -> dict:
    """Sync any pending Excel rows and return all stored emails."""
    excel_sync.sync_if_changed()
    emails_snapshot = vector_store.get_all_emails()
    return {
        "total": len(emails_snapshot),
        "emails": emails_snapshot,
    }
