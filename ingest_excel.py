import argparse
from datetime import date, datetime
import json
import os
import urllib.error
import urllib.request

from dotenv import load_dotenv
import openpyxl

load_dotenv()

DEFAULT_EXCEL_PATH = os.getenv(
    "EXCEL_FILE_PATH",
    r"C:\Users\aaashish\OneDrive - Capgemini\Book.xlsx",
)
DEFAULT_API_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")

HEADER_ALIASES = {
    "subject": "Subject",
    "sender": "Sender",
    "from": "Sender",
    "receiveddate": "ReceivedDate",
    "received_date": "ReceivedDate",
    "date": "ReceivedDate",
    "preview": "Preview",
    "bodypreview": "Preview",
    "messageid": "MessageId",
    "message_id": "MessageId",
    "id": "MessageId",
}
REQUIRED_FIELDS = ("Subject", "Sender", "ReceivedDate", "Preview", "MessageId")


def clean_excel_text(value: str) -> str:
    """Strip Excel XML escaped carriage returns (_x000D_) and outer whitespace."""
    return value.replace("_x000D_", "").strip()


def normalize_cell(value: object) -> str:
    """Convert an Excel cell value to a clean string."""
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return clean_excel_text(str(value))


def load_emails_from_excel(file_path: str, sheet_name: str | None = None) -> tuple[list[dict], int]:
    """Read email records from an Excel workbook, returning (emails, skipped_missing_id)."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Excel file not found: {file_path}")

    try:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    except PermissionError as exc:
        raise PermissionError(
            f"Cannot open '{file_path}' because it is locked by another process "
            "(close it in Excel and retry)."
        ) from exc

    try:
        if sheet_name:
            if sheet_name not in wb.sheetnames:
                raise ValueError(
                    f"Sheet '{sheet_name}' not found. Available sheets: {wb.sheetnames}"
                )
            ws = wb[sheet_name]
        else:
            ws = wb.active

        row_iter = ws.iter_rows(values_only=True)
        col_map: dict[int, str] = {}
        for row in row_iter:
            if not any(v is not None and str(v).strip() for v in row):
                continue
            for idx, raw_header in enumerate(row):
                key = normalize_cell(raw_header).lower().replace(" ", "")
                if key in HEADER_ALIASES:
                    col_map[idx] = HEADER_ALIASES[key]
            break

        missing_headers = [field for field in REQUIRED_FIELDS if field not in col_map.values()]
        if missing_headers:
            raise ValueError(
                f"Missing required column headers in '{file_path}': {missing_headers}. "
                f"Found columns mapped to: {sorted(set(col_map.values()))}"
            )

        emails: list[dict] = []
        skipped_missing_id = 0

        for row in row_iter:
            if not any(v is not None and str(v).strip() for v in row):
                continue
            record = {field: "" for field in REQUIRED_FIELDS}
            for idx, field in col_map.items():
                if idx < len(row):
                    record[field] = normalize_cell(row[idx])

            if not record["MessageId"]:
                skipped_missing_id += 1
                continue
            emails.append(record)

        return emails, skipped_missing_id
    finally:
        wb.close()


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
    """Ingest emails via the live FastAPI server if running, else directly via main.py."""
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
        from main import Email, ingest_emails

        mode = "direct (main.py -> FAISS)"
        for start in range(0, len(emails), batch_size):
            batch_models = [Email(**item) for item in emails[start : start + batch_size]]
            res = ingest_emails(batch_models)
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
