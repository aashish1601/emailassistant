import asyncio
import contextlib
from contextlib import asynccontextmanager
import faiss
import hmac
import json
import logging
import numpy as np
import os
import threading
import urllib.error
import urllib.request

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.responses import FileResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, ValidationError, field_validator

from ingest_excel import clean_excel_text, load_emails_from_excel

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("smartmail")

# Capgemini Generative Engine configuration
API_BASE = os.getenv(
    "CAPGEMINI_API_BASE",
    "https://openai.generative.engine.capgemini.com/v1",
).rstrip("/")
API_KEY = os.getenv("CAPGEMINI_API_KEY", "").strip()
if not API_KEY:
    raise RuntimeError("CAPGEMINI_API_KEY must be configured.")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
CHAT_MODEL = os.getenv("CHAT_MODEL", "claude-haiku-4-5-20251001").strip() or "claude-haiku-4-5-20251001"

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

# Automatic Excel sync configuration
EXCEL_FILE_PATH = os.getenv("EXCEL_FILE_PATH", "").strip()
EXCEL_SYNC_INTERVAL_SECONDS = max(0, int(os.getenv("EXCEL_SYNC_INTERVAL_SECONDS", "15")))
EXCEL_SYNC_BATCH_SIZE = 50

os.makedirs(INDEX_FOLDER, exist_ok=True)
index_lock = threading.Lock()
sync_lock = threading.Lock()
_last_excel_stat: tuple[int, int] | None = None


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


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


def require_api_key(
    provided_key: str | None = Security(api_key_header),
) -> None:
    """Enforce mandatory X-API-Key authentication on protected endpoints."""
    if not provided_key or not hmac.compare_digest(provided_key, APP_API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


def clean_email_dict(email: dict) -> dict:
    """Return a copy of an email dict with escaped Excel carriage returns removed."""
    return {
        key: clean_excel_text(val) if isinstance(val, str) else val
        for key, val in email.items()
    }


def format_email_text(email: Email) -> str:
    """Format an email record into plain text for embedding."""
    return (
        f"Subject: {clean_excel_text(email.Subject)}\n"
        f"Sender: {clean_excel_text(email.Sender)}\n"
        f"Date: {clean_excel_text(email.ReceivedDate)}\n"
        f"Content: {clean_excel_text(email.Preview)}"
    )


def post_capgemini_json(path: str, payload_dict: dict, service_label: str) -> dict:
    """Send an authenticated JSON POST request to the Capgemini Generative Engine."""
    if not API_KEY:
        raise HTTPException(status_code=500, detail=f"{service_label} service is not configured.")

    payload = json.dumps(payload_dict).encode("utf-8")
    request = urllib.request.Request(
        f"{API_BASE}{path}",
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
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        logger.error("%s API HTTP %s: %s", service_label, exc.code, err_body)
        raise HTTPException(
            status_code=502,
            detail=f"Upstream {service_label.lower()} service returned an error.",
        ) from exc
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        logger.error("%s API request failed: %s", service_label, exc)
        raise HTTPException(
            status_code=502,
            detail=f"Failed to reach upstream {service_label.lower()} service.",
        ) from exc


def generate_embeddings(texts: list[str]) -> np.ndarray:
    """Call the Capgemini embeddings endpoint and validate float32 output."""
    body = post_capgemini_json(
        "/embeddings",
        {"model": EMBEDDING_MODEL, "input": texts},
        "Embedding",
    )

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


def generate_rag_answer(question: str, sources: list[dict]) -> str:
    """Generate a grounded answer from retrieved email snippets via Capgemini chat API."""
    context_blocks = []
    for i, item in enumerate(sources, start=1):
        email = item["email"]
        context_blocks.append(
            f"[Email {i}]\n"
            f"Subject: {email.get('Subject', '')}\n"
            f"Sender: {email.get('Sender', '')}\n"
            f"Date: {email.get('ReceivedDate', '')}\n"
            f"Preview: {email.get('Preview', '')}"
        )
    context = "\n\n".join(context_blocks)

    body = post_capgemini_json(
        "/chat/completions",
        {
            "model": CHAT_MODEL,
            "temperature": 0.2,
            "max_tokens": 1024,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are SmartMail AI, an email assistant. Answer the user's question "
                        "using only the provided email excerpts. Mention relevant email subjects, "
                        "senders, or dates when helpful. If the answer is not in the emails, say so."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Emails:\n{context}\n\nQuestion: {question}",
                },
            ],
        },
        "Chat",
    )

    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise HTTPException(status_code=502, detail="Unexpected response from upstream chat service.")
    content = choices[0].get("message", {}).get("content")
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(status_code=502, detail="Upstream chat service returned an empty answer.")
    return content.strip()


def persist_state() -> None:
    """Persist FAISS index and email metadata atomically."""
    index_tmp = f"{INDEX_FILE}.tmp"
    email_tmp = f"{EMAIL_FILE}.tmp"

    faiss.write_index(index, index_tmp)
    with open(email_tmp, "w", encoding="utf-8") as f:
        json.dump(stored_emails, f, indent=4)

    os.replace(index_tmp, INDEX_FILE)
    os.replace(email_tmp, EMAIL_FILE)


def ingest_email_records(emails: list[Email]) -> dict:
    """Deduplicate, embed, and store validated email records in FAISS."""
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
            stored_emails.append(email.model_dump())
            indexed_message_ids.add(email.MessageId)

        persist_state()
        total = index.ntotal

    return {
        "status": "success",
        "new_emails": len(new_emails),
        "skipped_duplicates": skipped_duplicates,
        "total_indexed": total,
    }


def sync_excel_if_changed() -> dict:
    """Sync new rows from EXCEL_FILE_PATH into FAISS whenever the file changes."""
    global _last_excel_stat

    if not EXCEL_FILE_PATH or not os.path.exists(EXCEL_FILE_PATH):
        return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

    with sync_lock:
        try:
            stat_res = os.stat(EXCEL_FILE_PATH)
        except OSError as exc:
            logger.warning("Cannot stat Excel file '%s': %s", EXCEL_FILE_PATH, exc)
            return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

        current_stat = (stat_res.st_mtime_ns, stat_res.st_size)
        if current_stat == _last_excel_stat:
            return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

        try:
            raw_emails, _ = load_emails_from_excel(EXCEL_FILE_PATH)
        except PermissionError:
            logger.warning("Excel file '%s' is locked (open in Excel); skipping sync.", EXCEL_FILE_PATH)
            return {"synced": False, "new_emails": 0, "skipped_duplicates": 0, "locked": True}
        except (FileNotFoundError, ValueError) as exc:
            logger.error("Failed reading Excel file '%s': %s", EXCEL_FILE_PATH, exc)
            return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

        validated: list[Email] = []
        for item in raw_emails:
            try:
                validated.append(Email(**item))
            except ValidationError as exc:
                logger.warning("Skipping invalid Excel row: %s", exc)

        total_new = 0
        total_dups = 0
        for start in range(0, len(validated), EXCEL_SYNC_BATCH_SIZE):
            batch = validated[start : start + EXCEL_SYNC_BATCH_SIZE]
            try:
                res = ingest_email_records(batch)
            except HTTPException as exc:
                logger.error("Excel sync embedding failed: %s", exc.detail)
                return {
                    "synced": False,
                    "new_emails": total_new,
                    "skipped_duplicates": total_dups,
                }
            total_new += res["new_emails"]
            total_dups += res["skipped_duplicates"]

        _last_excel_stat = current_stat
        return {
            "synced": True,
            "new_emails": total_new,
            "skipped_duplicates": total_dups,
        }


def search_index(query: str, top_k: int) -> list[dict]:
    """Embed query and retrieve the top_k closest email records from FAISS."""
    with index_lock:
        if index.ntotal == 0:
            return []

    query_embedding = generate_embeddings([query])

    with index_lock:
        if index.ntotal == 0:
            return []
        k = min(top_k, index.ntotal)
        distances, indices = index.search(query_embedding, k)

        results = []
        for distance, idx in zip(distances[0], indices[0]):
            if idx < 0 or idx >= len(stored_emails):
                continue
            results.append(
                {
                    "distance": float(distance),
                    "email": clean_email_dict(stored_emails[idx]),
                }
            )
        return results


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Run background Excel sync loop while the FastAPI app is running."""
    stop_event = asyncio.Event()
    watcher_task: asyncio.Task | None = None

    async def watch_excel_loop() -> None:
        while not stop_event.is_set():
            try:
                res = await asyncio.to_thread(sync_excel_if_changed)
                if res.get("new_emails", 0) > 0:
                    logger.info("Background Excel sync indexed %d new email(s).", res["new_emails"])
            except Exception as exc:
                logger.warning("Background Excel sync error: %s", exc)

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=EXCEL_SYNC_INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                continue

    if EXCEL_FILE_PATH and EXCEL_SYNC_INTERVAL_SECONDS > 0:
        watcher_task = asyncio.create_task(watch_excel_loop())

    try:
        yield
    finally:
        stop_event.set()
        if watcher_task is not None:
            watcher_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher_task


app = FastAPI(title="SmartMail AI", lifespan=lifespan)


UI_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")


@app.get("/")
def home():
    with index_lock:
        total = index.ntotal
    return {
        "message": "SmartMail AI Backend Running",
        "indexed_emails": total,
    }


@app.get("/ui", include_in_schema=False)
def serve_ui():
    """Serve the SmartMail AI web chat interface."""
    return FileResponse(UI_FILE)


@app.post("/ingest-emails", dependencies=[Depends(require_api_key)])
def ingest_emails(emails: list[Email]):
    return ingest_email_records(emails)


@app.post("/sync-excel", dependencies=[Depends(require_api_key)])
def sync_excel_endpoint():
    """Manually trigger an incremental sync from the configured Excel file."""
    return sync_excel_if_changed()


@app.post("/search", dependencies=[Depends(require_api_key)])
def search_emails(request: SearchRequest):
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")

    sync_info = sync_excel_if_changed()
    results = search_index(query, request.top_k)

    return {
        "query": query,
        "synced_new_emails": sync_info["new_emails"],
        "results": results,
    }


@app.post("/ask", dependencies=[Depends(require_api_key)])
def ask_emails(request: AskRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    sync_info = sync_excel_if_changed()
    results = search_index(question, request.top_k)
    if not results:
        return {
            "question": question,
            "answer": "No indexed emails are available yet.",
            "synced_new_emails": sync_info["new_emails"],
            "sources": [],
        }

    answer = generate_rag_answer(question, results)
    return {
        "question": question,
        "answer": answer,
        "synced_new_emails": sync_info["new_emails"],
        "sources": results,
    }


@app.get("/emails", dependencies=[Depends(require_api_key)])
def get_emails():
    sync_excel_if_changed()
    with index_lock:
        emails_snapshot = [clean_email_dict(email) for email in stored_emails]
    return {
        "total": len(emails_snapshot),
        "emails": emails_snapshot,
    }
