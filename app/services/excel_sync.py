import asyncio
import logging
import os
import threading

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas import Email
from app.services.excel_reader import load_emails_from_excel
from app.services.vector_store import EmailVectorStore

logger = logging.getLogger("smartmail.excel_sync")


class ExcelSyncService:
    """Incrementally syncs new email rows from an Excel workbook into FAISS."""

    def __init__(
        self,
        excel_file_path: str,
        vector_store: EmailVectorStore,
        interval_seconds: int = 15,
        batch_size: int = 50,
    ) -> None:
        self.excel_file_path = excel_file_path
        self.vector_store = vector_store
        self.interval_seconds = max(0, interval_seconds)
        self.batch_size = batch_size
        self._lock = threading.Lock()
        self._last_stat: tuple[int, int] | None = None

    def sync_if_changed(self) -> dict:
        """Read and ingest new rows from excel_file_path if its file stat changed."""
        if not self.excel_file_path or not os.path.exists(self.excel_file_path):
            return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

        with self._lock:
            try:
                stat_res = os.stat(self.excel_file_path)
            except OSError as exc:
                logger.warning("Cannot stat Excel file '%s': %s", self.excel_file_path, exc)
                return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

            current_stat = (stat_res.st_mtime_ns, stat_res.st_size)
            if current_stat == self._last_stat:
                return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

            try:
                raw_emails, _ = load_emails_from_excel(self.excel_file_path)
            except PermissionError:
                logger.warning(
                    "Excel file '%s' is locked (open in Excel); skipping sync.",
                    self.excel_file_path,
                )
                return {
                    "synced": False,
                    "new_emails": 0,
                    "skipped_duplicates": 0,
                    "locked": True,
                }
            except (FileNotFoundError, ValueError) as exc:
                logger.error("Failed reading Excel file '%s': %s", self.excel_file_path, exc)
                return {"synced": False, "new_emails": 0, "skipped_duplicates": 0}

            validated: list[Email] = []
            for item in raw_emails:
                try:
                    validated.append(Email(**item))
                except ValidationError as exc:
                    logger.warning("Skipping invalid Excel row: %s", exc)

            total_new = 0
            total_dups = 0
            for start in range(0, len(validated), self.batch_size):
                batch = validated[start : start + self.batch_size]
                try:
                    res = self.vector_store.ingest_emails(batch)
                except HTTPException as exc:
                    logger.error("Excel sync embedding failed: %s", exc.detail)
                    return {
                        "synced": False,
                        "new_emails": total_new,
                        "skipped_duplicates": total_dups,
                    }
                total_new += res["new_emails"]
                total_dups += res["skipped_duplicates"]

            self._last_stat = current_stat
            return {
                "synced": True,
                "new_emails": total_new,
                "skipped_duplicates": total_dups,
            }

    async def watch_loop(self, stop_event: asyncio.Event) -> None:
        """Periodically sync new Excel rows while the server runs."""
        while not stop_event.is_set():
            try:
                res = await asyncio.to_thread(self.sync_if_changed)
                if res.get("new_emails", 0) > 0:
                    logger.info(
                        "Background Excel sync indexed %d new email(s).",
                        res["new_emails"],
                    )
            except Exception as exc:
                logger.warning("Background Excel sync error: %s", exc)

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                continue
