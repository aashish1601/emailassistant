import json
import os
import threading

import faiss

from app.schemas import Email
from app.services.capgemini_client import CapgeminiClient
from app.services.excel_reader import clean_excel_text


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


class EmailVectorStore:
    """Thread-safe FAISS vector store and email metadata persistence manager."""

    def __init__(self, index_folder: str, dimension: int, client: CapgeminiClient) -> None:
        self.index_folder = index_folder
        self.dimension = dimension
        self.client = client
        self.index_file = os.path.join(index_folder, "index.faiss")
        self.email_file = os.path.join(index_folder, "emails.json")
        self._lock = threading.Lock()

        os.makedirs(self.index_folder, exist_ok=True)
        self.index, self.stored_emails = self._load_state()
        self.indexed_message_ids: set[str] = {
            email["MessageId"].strip()
            for email in self.stored_emails
            if isinstance(email, dict)
            and isinstance(email.get("MessageId"), str)
            and email["MessageId"].strip()
        }

    def _load_state(self) -> tuple[faiss.Index, list[dict]]:
        """Load existing FAISS index and email metadata, validating consistency."""
        if os.path.exists(self.index_file):
            loaded_index = faiss.read_index(self.index_file)
            if loaded_index.d != self.dimension:
                raise RuntimeError(
                    f"FAISS index dimension ({loaded_index.d}) does not match "
                    f"EMBEDDING_DIMENSION ({self.dimension})."
                )
        else:
            loaded_index = faiss.IndexFlatL2(self.dimension)

        if os.path.exists(self.email_file):
            with open(self.email_file, "r", encoding="utf-8-sig") as f:
                loaded_emails = json.load(f)
            if not isinstance(loaded_emails, list):
                raise RuntimeError(f"{self.email_file} must contain a JSON array.")
        else:
            loaded_emails = []

        if loaded_index.ntotal != len(loaded_emails):
            raise RuntimeError(
                f"FAISS index count ({loaded_index.ntotal}) does not match "
                f"stored email count ({len(loaded_emails)})."
            )

        return loaded_index, loaded_emails

    def _persist_state(self) -> None:
        """Persist FAISS index and email metadata via temp staging + atomic rename."""
        index_tmp = f"{self.index_file}.tmp"
        email_tmp = f"{self.email_file}.tmp"

        faiss.write_index(self.index, index_tmp)
        with open(email_tmp, "w", encoding="utf-8") as f:
            json.dump(self.stored_emails, f, indent=4)

        os.replace(index_tmp, self.index_file)
        os.replace(email_tmp, self.email_file)

    @property
    def total_indexed(self) -> int:
        """Return the current number of indexed emails."""
        with self._lock:
            return self.index.ntotal

    def get_all_emails(self) -> list[dict]:
        """Return a snapshot of all stored emails with cleaned display text."""
        with self._lock:
            return [clean_email_dict(email) for email in self.stored_emails]

    def ingest_emails(self, emails: list[Email]) -> dict:
        """Deduplicate, embed, and store validated email records in FAISS."""
        if not emails:
            return {
                "status": "success",
                "new_emails": 0,
                "skipped_duplicates": 0,
                "total_indexed": self.total_indexed,
            }

        with self._lock:
            seen_in_batch: set[str] = set()
            new_emails: list[Email] = []
            skipped_duplicates = 0

            for email in emails:
                if (
                    email.MessageId in self.indexed_message_ids
                    or email.MessageId in seen_in_batch
                ):
                    skipped_duplicates += 1
                    continue
                seen_in_batch.add(email.MessageId)
                new_emails.append(email)

            if not new_emails:
                return {
                    "status": "success",
                    "new_emails": 0,
                    "skipped_duplicates": skipped_duplicates,
                    "total_indexed": self.index.ntotal,
                }

            texts = [format_email_text(email) for email in new_emails]
            embeddings = self.client.embed_texts(texts)

            self.index.add(embeddings)
            for email in new_emails:
                self.stored_emails.append(email.model_dump())
                self.indexed_message_ids.add(email.MessageId)

            self._persist_state()
            total = self.index.ntotal

        return {
            "status": "success",
            "new_emails": len(new_emails),
            "skipped_duplicates": skipped_duplicates,
            "total_indexed": total,
        }

    def search(self, query: str, top_k: int) -> list[dict]:
        """Embed a query and retrieve the top_k closest email records from FAISS."""
        if self.total_indexed == 0:
            return []

        query_embedding = self.client.embed_texts([query])

        with self._lock:
            if self.index.ntotal == 0:
                return []
            k = min(top_k, self.index.ntotal)
            distances, indices = self.index.search(query_embedding, k)

            results = []
            for distance, idx in zip(distances[0], indices[0]):
                if idx < 0 or idx >= len(self.stored_emails):
                    continue
                results.append(
                    {
                        "distance": float(distance),
                        "email": clean_email_dict(self.stored_emails[idx]),
                    }
                )
            return results
