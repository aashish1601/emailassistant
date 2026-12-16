from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_rag_service
from app.schemas import AskRequest, SearchRequest
from app.security import require_api_key
from app.services.rag_service import RagService

router = APIRouter()


@router.post("/search", dependencies=[Depends(require_api_key)])
def search_emails(
    request: SearchRequest,
    rag_service: RagService = Depends(get_rag_service),
) -> dict:
    """Sync new Excel emails and search FAISS for the top matching records."""
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")
    return rag_service.search(query, request.top_k)


@router.post("/ask", dependencies=[Depends(require_api_key)])
def ask_emails(
    request: AskRequest,
    rag_service: RagService = Depends(get_rag_service),
) -> dict:
    """Sync new Excel emails, retrieve relevant context, and answer via LLM."""
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    return rag_service.ask(question, request.top_k)
