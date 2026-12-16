import argparse
import json
import os
import urllib.error
import urllib.request

from dotenv import load_dotenv

from app.dependencies import get_vector_store
from app.schemas import Email
from app.services.excel_reader import (
    clean_excel_text,
    load_emails_from_excel,
    normalize_cell,
)

load_dotenv()

DEFAULT_EXCEL_PATH = os.getenv(
    "EXCEL_FILE_PATH",
    r"C:\Users\aaashish\OneDrive - Capgemini\Book.xlsx",
)
DEFAULT_API_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


def is_server_running(api_url: str) -> bool:
    """Check whether the local FastAPI server is reachable."""
    try:
        with urllib.request.urlopen(f"{api_url}/", timeout=2) as resp:
            return resp.status == 200
    except OSError:
        return False


def post_batch_to_api(api_url: str, api_key: str, batch: list[dict]) -> dict:
    """Send a batch of emails to the running FastAPI /ingest-emails endpoint."""
    payload = json.dumps(batch).encode("utf-8")
    req = urllib.request.Request(
        f"{api_url}/ingest-emails",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "X-API-Key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"FastAPI HTTP {exc.code}: {detail}") from exc


def ingest_batches(emails: list[dict], api_url: str, batch_size: int = 50) -> dict:
    """Ingest emails via the live FastAPI server if running, else directly into FAISS."""
    total_new = 0
    total_dups = 0
    total_indexed = 0

    if is_server_running(api_url):
        api_key = os.getenv("APP_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("APP_API_KEY must be set in .env to call the FastAPI server.")
        mode = f"FastAPI ({api_url})"
        for start in range(0, len(emails), batch_size):
            res = post_batch_to_api(api_url, api_key, emails[start : start + batch_size])
            total_new += res["new_emails"]
            total_dups += res["skipped_duplicates"]
            total_indexed = res["total_indexed"]
    else:
        vector_store = get_vector_store()
        mode = "direct (EmailVectorStore -> FAISS)"
        for start in range(0, len(emails), batch_size):
            batch_models = [Email(**item) for item in emails[start : start + batch_size]]
            res = vector_store.ingest_emails(batch_models)
            total_new += res["new_emails"]
            total_dups += res["skipped_duplicates"]
            total_indexed = res["total_indexed"]

    return {
        "mode": mode,
        "new_emails": total_new,
        "skipped_duplicates": total_dups,
        "total_indexed": total_indexed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest emails from Excel into SmartMail FAISS.")
    parser.add_argument("--file", default=DEFAULT_EXCEL_PATH, help="Path to the Excel (.xlsx) file.")
    parser.add_argument("--sheet", default=None, help="Optional worksheet name (defaults to active sheet).")
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help="Running FastAPI base URL.")
    parser.add_argument("--batch-size", type=int, default=50, help="Emails per embedding batch.")
    args = parser.parse_args()

    emails, skipped_missing_id = load_emails_from_excel(args.file, args.sheet)
    print(f"Loaded {len(emails)} email(s) from '{args.file}' (skipped_missing_id={skipped_missing_id}).")

    if not emails:
        print("No valid emails to ingest.")
        return

    summary = ingest_batches(emails, args.api_url, args.batch_size)
    print(
        f"Ingested via {summary['mode']}: "
        f"new_emails={summary['new_emails']}, "
        f"skipped_duplicates={summary['skipped_duplicates']}, "
        f"total_indexed={summary['total_indexed']}"
    )


if __name__ == "__main__":
    main()
