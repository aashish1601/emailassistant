from datetime import date, datetime
import os
import openpyxl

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


def load_emails_from_excel(
    file_path: str, sheet_name: str | None = None
) -> tuple[list[dict], int]:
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
