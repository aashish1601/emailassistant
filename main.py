from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, field_validator
from dotenv import load_dotenv

import faiss
import hmac
import json
import logging
import numpy as np
import os
import threading
import urllib.error
import urllib.request

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("smartmail")

app = FastAPI(title="SmartMail AI")

# Capgemini Generative Engine embedding configuration
API_BASE = os.getenv(
    "CAPGEMINI_API_BASE",
    "https://openai.generative.engine.capgemini.com/v1",
).rstrip("/")
API_KEY = os.getenv("CAPGEMINI_API_KEY", "").strip()
if not API_KEY:
    raise RuntimeError("CAPGEMINI_API_KEY must be configured.")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

# Required API key to protect backend endpoints
APP_API_KEY = os.getenv("APP_API_KEY", "").strip()
if not APP_API_KEY:
    raise RuntimeError("APP_API_KEY must be configured.")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# FAISS configuration
DIMENSION = int(os.getenv("EMBEDDING_DIMENSION", "1536"))

INDEX_FOLDER = os.getenv("INDEX_FOLDER", "faiss_index").strip() or "faiss_index"
INDEX_FILE = os.path.join(INDEX_FOLDER, "index.faiss")
EMAIL_FILE = os.path.join(INDEX_FOLDER, "emails.json")

os.makedirs(INDEX_FOLDER, exist_ok=True)
index_lock = threading.Lock()


def load_state() -> tuple[faiss.Index, list[dict]]:
    """Load existing FAISS index and email metadata, validating consistency."""
    if os.path.exists(INDEX_FILE):
        loaded_index = faiss.read_index(INDEX_FILE)
        if loaded_index.d != DIMENSION:
            raise RuntimeError(
                f"FAISS index dimension ({loaded_index.d}) does not match "
                f"EMBEDDING_DIMENSION ({DIMENSION})."
            )
    else:
        loaded_index = faiss.IndexFlatL2(DIMENSION)

    if os.path.exists(EMAIL_FILE):
        with open(EMAIL_FILE, "r", encoding="utf-8") as f:
            loaded_emails = json.load(f)
        if not isinstance(loaded_emails, list):
            raise RuntimeError(f"{EMAIL_FILE} must contain a JSON array.")
    else:
        loaded_emails = []

    if loaded_index.ntotal != len(loaded_emails):
        raise RuntimeError(
            f"FAISS index count ({loaded_index.ntotal}) does not match "
            f"stored email count ({len(loaded_emails)})."
        )

    return loaded_index, loaded_emails


index, stored_emails = load_state()
indexed_message_ids: set[str] = {
    email["MessageId"].strip()
    for email in stored_emails
    if isinstance(email, dict) and isinstance(email.get("MessageId"), str) and email["MessageId"].strip()
}


class Email(BaseModel):
    Subject: str
    Sender: str
    ReceivedDate: str
    Preview: str
    MessageId: str = Field(..., min_length=1)

    @field_validator("MessageId")
    @classmethod
    def validate_message_id(cls, value: str) -> str:
        """Normalize MessageId and reject whitespace-only values."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("MessageId must not be empty.")
        return cleaned


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


def require_api_key(
    provided_key: str | None = Security(api_key_header),
) -> None:
    """Enforce mandatory X-API-Key authentication on protected endpoints."""
    if not provided_key or not hmac.compare_digest(provided_key, APP_API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


def format_email_text(email: Email) -> str:
    """Format an email record into plain text for embedding."""
    return (
        f"Subject: {email.Subject}\n"
        f"Sender: {email.Sender}\n"
        f"Date: {email.ReceivedDate}\n"
        f"Content: {email.Preview}"
    )


def generate_embeddings(texts: list[str]) -> np.ndarray:
    """Call the Capgemini embeddings endpoint and validate float32 output."""
    if not API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Embedding service is not configured.",
        )

    payload = json.dumps({"model": EMBEDDING_MODEL, "input": texts}).encode("utf-8")
    request = urllib.request.Request(
        f"{API_BASE}/embeddings",
        data=payload,
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        logger.error("Embedding API HTTP %s: %s", exc.code, err_body)
        raise HTTPException(
            status_code=502,
            detail="Upstream embedding service returned an error.",
        ) from exc
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        logger.error("Embedding API request failed: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Failed to reach upstream embedding service.",
        ) from exc

    data = body.get("data")
    if not isinstance(data, list) or len(data) != len(texts):
        logger.error("Unexpected embedding response shape: %s", list(body.keys()))
        raise HTTPException(
            status_code=502,
            detail="Unexpected response from upstream embedding service.",
        )

    items = sorted(data, key=lambda item: item["index"])
    embeddings = np.array([item["embedding"] for item in items], dtype=np.float32)

    if embeddings.ndim != 2 or embeddings.shape != (len(texts), DIMENSION):
        raise HTTPException(
            status_code=502,
            detail=(
                f"Embedding shape {embeddings.shape} does not match expected "
                f"({len(texts)}, {DIMENSION})."
            ),
        )

    return embeddings


def persist_state() -> None:
    """Persist FAISS index and email metadata atomically."""
    index_tmp = f"{INDEX_FILE}.tmp"
    email_tmp = f"{EMAIL_FILE}.tmp"

    faiss.write_index(index, index_tmp)
    with open(email_tmp, "w", encoding="utf-8") as f:
        json.dump(stored_emails, f, indent=4)

    os.replace(index_tmp, INDEX_FILE)
    os.replace(email_tmp, EMAIL_FILE)


@app.get("/")
def home():
    with index_lock:
        total = index.ntotal
    return {
        "message": "SmartMail AI Backend Running",
        "indexed_emails": total,
    }


@app.post("/ingest-emails", dependencies=[Depends(require_api_key)])
def ingest_emails(emails: list[Email]):
    if not emails:
        with index_lock:
            total = index.ntotal
        return {
            "status": "success",
            "new_emails": 0,
            "skipped_duplicates": 0,
            "total_indexed": total,
        }

    with index_lock:
        seen_in_batch: set[str] = set()
        new_emails: list[Email] = []
        skipped_duplicates = 0

        for email in emails:
            if email.MessageId in indexed_message_ids or email.MessageId in seen_in_batch:
                skipped_duplicates += 1
                continue
            seen_in_batch.add(email.MessageId)
            new_emails.append(email)

        if not new_emails:
            return {
                "status": "success",
                "new_emails": 0,
                "skipped_duplicates": skipped_duplicates,
                "total_indexed": index.ntotal,
            }

        texts = [format_email_text(email) for email in new_emails]
        embeddings = generate_embeddings(texts)

        index.add(embeddings)
        for email in new_emails:
            email_dict = email.model_dump()
            stored_emails.append(email_dict)
            indexed_message_ids.add(email.MessageId)

        persist_state()
        total = index.ntotal

    return {
        "status": "success",
        "new_emails": len(new_emails),
        "skipped_duplicates": skipped_duplicates,
        "total_indexed": total,
    }


@app.post("/search", dependencies=[Depends(require_api_key)])
def search_emails(request: SearchRequest):
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")

    with index_lock:
        if index.ntotal == 0:
            return {"query": query, "results": []}

    query_embedding = generate_embeddings([query])

    with index_lock:
        if index.ntotal == 0:
            return {"query": query, "results": []}
        k = min(request.top_k, index.ntotal)
        distances, indices = index.search(query_embedding, k)

        results = []
        for distance, idx in zip(distances[0], indices[0]):
            if idx < 0 or idx >= len(stored_emails):
                continue
            results.append(
                {
                    "distance": float(distance),
                    "email": stored_emails[idx],
                }
            )

    return {
        "query": query,
        "results": results,
    }


@app.get("/emails", dependencies=[Depends(require_api_key)])
def get_emails():
    with index_lock:
        emails_snapshot = list(stored_emails)
    return {
        "total": len(emails_snapshot),
        "emails": emails_snapshot,
    }
