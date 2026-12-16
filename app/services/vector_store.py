from datetime import datetime
import json
import logging
import os
import threading

from fastapi import HTTPException
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.vectorstores import VectorStoreRetriever
from langchain_text_splitters import RecursiveCharacterTextSplitter
import openai

from app.schemas import Email
from app.services.capgemini_client import CapgeminiClient
from app.services.excel_reader import clean_excel_text

logger = logging.getLogger("smartmail.vector_store")


def clean_email_dict(email: dict) -> dict:
    """Return a copy of an email dict with escaped Excel carriage returns removed."""
    return {
        key: clean_excel_text(val) if isinstance(val, str) else val
        for key, val in email.items()
    }


def parse_received_timestamp(value: str) -> float:
    """Parse ISO-8601 ReceivedDate strings to a sortable UTC timestamp."""
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def format_email_text(email: Email) -> str:
    """Format an email record into plain text for LangChain Document ingestion."""
    return (
        f"Subject: {clean_excel_text(email.Subject)}\n"
        f"Sender: {clean_excel_text(email.Sender)}\n"
        f"Date: {clean_excel_text(email.ReceivedDate)}\n"
        f"Content: {clean_excel_text(email.Preview)}"
    )


def documents_to_sources(docs: list[Document]) -> list[dict]:
    """Convert retrieved LangChain Documents into API source payloads."""
    sources = []
    for doc in docs:
        metadata = dict(doc.metadata)
        distance = float(metadata.pop("distance", 0.0))
        sources.append({"distance": distance, "email": metadata})
    return sources


class EmailVectorStore:
    """Thread-safe LangChain FAISS vector store with MessageId deduplication."""

    def __init__(
        self,
        index_folder: str,
        dimension: int,
        client: CapgeminiClient,
        chunk_size: int = 1000,
        chunk_overlap: int = 150,
    ) -> None:
        self.index_folder = index_folder
        self.dimension = dimension
        self.client = client
        self.index_file = os.path.join(index_folder, "index.faiss")
        self.pkl_file = os.path.join(index_folder, "index.pkl")
        self.email_file = os.path.join(index_folder, "emails.json")
        self._lock = threading.Lock()
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

        os.makedirs(self.index_folder, exist_ok=True)
        self.vectorstore: FAISS | None = None
        self.stored_emails: list[dict] = []
        self.indexed_message_ids: set[str] = set()
        self._pending_legacy_emails: list[Email] = []
        self._migrating = False
        self._load_state()

    def _load_state(self) -> None:
        """Load existing LangChain FAISS store and email metadata."""
        if os.path.exists(self.email_file):
            with open(self.email_file, "r", encoding="utf-8-sig") as f:
                loaded_emails = json.load(f)
            if not isinstance(loaded_emails, list):
                raise RuntimeError(f"{self.email_file} must contain a JSON array.")
        else:
            loaded_emails = []

        has_lc_store = os.path.exists(self.index_file) and os.path.exists(self.pkl_file)
        if has_lc_store:
            loaded_vs = FAISS.load_local(
                self.index_folder,
                self.client.embeddings,
                allow_dangerous_deserialization=True,
            )
            if loaded_vs.index.d != self.dimension:
                raise RuntimeError(
                    f"FAISS index dimension ({loaded_vs.index.d}) does not match "
                    f"EMBEDDING_DIMENSION ({self.dimension})."
                )
            self.vectorstore = loaded_vs
            self.stored_emails = loaded_emails
            self.indexed_message_ids = {
                email["MessageId"].strip()
                for email in loaded_emails
                if isinstance(email, dict)
                and isinstance(email.get("MessageId"), str)
                and email["MessageId"].strip()
            }
        elif loaded_emails:
            # Defer migrating pre-LangChain emails.json until the first active operation.
            logger.info(
                "Detected %d pre-LangChain email(s) in '%s'; will migrate on first sync/query.",
                len(loaded_emails),
                self.email_file,
            )
            for item in loaded_emails:
                if isinstance(item, dict) and item.get("MessageId"):
                    self._pending_legacy_emails.append(Email(**clean_email_dict(item)))

    def _ensure_migrated(self) -> None:
        """Migrate legacy pre-LangChain emails into LangChain FAISS if needed."""
        if not self._pending_legacy_emails or self._migrating:
            return
        self._migrating = True
        try:
            self.ingest_emails(list(self._pending_legacy_emails))
            self._pending_legacy_emails.clear()
        finally:
            self._migrating = False

    def _persist_state(self) -> None:
        """Persist LangChain FAISS store and email metadata."""
        if self.vectorstore is not None:
            self.vectorstore.save_local(self.index_folder)

        email_tmp = f"{self.email_file}.tmp"
        with open(email_tmp, "w", encoding="utf-8") as f:
            json.dump(self.stored_emails, f, indent=4)
        os.replace(email_tmp, self.email_file)

    @property
    def total_indexed(self) -> int:
        """Return the current number of unique indexed emails."""
        with self._lock:
            if self._pending_legacy_emails and not self.stored_emails:
                return len(self._pending_legacy_emails)
            return len(self.stored_emails)

    def get_all_emails(self) -> list[dict]:
        """Return a snapshot of all stored emails with cleaned display text."""
        with self._lock:
            if self._pending_legacy_emails and not self.stored_emails:
                return [email.model_dump() for email in self._pending_legacy_emails]
            return [clean_email_dict(email) for email in self.stored_emails]

    def _emails_to_documents(self, emails: list[Email]) -> list[Document]:
        """Convert validated emails into chunked LangChain Document objects."""
        raw_docs = [
            Document(
                page_content=format_email_text(email),
                metadata=clean_email_dict(email.model_dump()),
            )
            for email in emails
        ]
        return self.text_splitter.split_documents(raw_docs)

    def ingest_emails(self, emails: list[Email]) -> dict:
        """Deduplicate, split into Documents, embed, and store in LangChain FAISS."""
        self._ensure_migrated()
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
                    "total_indexed": len(self.stored_emails),
                }

            documents = self._emails_to_documents(new_emails)
            try:
                if self.vectorstore is None:
                    self.vectorstore = FAISS.from_documents(
                        documents,
                        self.client.embeddings,
                    )
                else:
                    self.vectorstore.add_documents(documents)
            except openai.OpenAIError as exc:
                logger.error("LangChain FAISS embedding failed: %s", exc)
                raise HTTPException(
                    status_code=502,
                    detail="Upstream embedding service returned an error.",
                ) from exc

            if self.vectorstore.index.d != self.dimension:
                raise HTTPException(
                    status_code=502,
                    detail=(
                        f"Embedding dimension {self.vectorstore.index.d} does not match "
                        f"expected {self.dimension}."
                    ),
                )

            for email in new_emails:
                self.stored_emails.append(email.model_dump())
                self.indexed_message_ids.add(email.MessageId)

            self._persist_state()
            total = len(self.stored_emails)

        return {
            "status": "success",
            "new_emails": len(new_emails),
            "skipped_duplicates": skipped_duplicates,
            "total_indexed": total,
        }

    def get_retriever(self, top_k: int = 5) -> VectorStoreRetriever:
        """Return a standard LangChain VectorStoreRetriever for the FAISS index."""
        if self.vectorstore is None:
            raise RuntimeError("Vector store is empty; ingest emails first.")
        return self.vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": top_k},
        )

    def retrieve_documents(self, query: str, top_k: int) -> list[Document]:
        """Retrieve unique top_k email Documents with FAISS L2 distance in metadata."""
        self._ensure_migrated()

        with self._lock:
            if self.vectorstore is None or self.vectorstore.index.ntotal == 0:
                return []

            total_vectors = self.vectorstore.index.ntotal
            fetch_k = min(max(top_k * 2, top_k), total_vectors)
            try:
                docs_with_scores = self.vectorstore.similarity_search_with_score(
                    query,
                    k=fetch_k,
                )
            except openai.OpenAIError as exc:
                logger.error("Query embedding failed: %s", exc)
                raise HTTPException(
                    status_code=502,
                    detail="Upstream embedding service returned an error.",
                ) from exc

            results: list[Document] = []
            seen_ids: set[str] = set()
            for doc, score in docs_with_scores:
                metadata = clean_email_dict(dict(doc.metadata))
                msg_id = str(metadata.get("MessageId", "")).strip()
                if msg_id and msg_id in seen_ids:
                    continue
                if msg_id:
                    seen_ids.add(msg_id)
                metadata["distance"] = float(score)
                results.append(
                    Document(
                        page_content=clean_excel_text(doc.page_content),
                        metadata=metadata,
                    )
                )
                if len(results) >= top_k:
                    break
            return results

    def retrieve_recent_documents(self, top_k: int) -> list[Document]:
        """Return the top_k most recent emails sorted by ReceivedDate descending."""
        self._ensure_migrated()

        with self._lock:
            if not self.stored_emails:
                return []

            sorted_emails = sorted(
                self.stored_emails,
                key=lambda item: parse_received_timestamp(str(item.get("ReceivedDate", ""))),
                reverse=True,
            )[:top_k]

            docs: list[Document] = []
            for item in sorted_emails:
                cleaned = clean_email_dict(item)
                cleaned["distance"] = 0.0
                email_obj = Email(**{k: cleaned.get(k, "") for k in ("Subject", "Sender", "ReceivedDate", "Preview", "MessageId")})
                docs.append(
                    Document(
                        page_content=format_email_text(email_obj),
                        metadata=cleaned,
                    )
                )
            return docs

    def search(self, query: str, top_k: int) -> list[dict]:
        """Retrieve matching emails formatted as distance + email metadata dicts."""
        return documents_to_sources(self.retrieve_documents(query, top_k))
