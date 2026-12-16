from app.services.capgemini_client import CapgeminiClient
from app.services.excel_sync import ExcelSyncService
from app.services.vector_store import EmailVectorStore

SYSTEM_PROMPT = (
    "You are SmartMail AI, an email assistant. Answer the user's question "
    "using only the provided email excerpts. Mention relevant email subjects, "
    "senders, or dates when helpful. If the answer is not in the emails, say so."
)


class RagService:
    """Orchestrates Excel sync, FAISS retrieval, and grounded LLM answers."""

    def __init__(
        self,
        vector_store: EmailVectorStore,
        excel_sync: ExcelSyncService,
        client: CapgeminiClient,
    ) -> None:
        self.vector_store = vector_store
        self.excel_sync = excel_sync
        self.client = client

    def search(self, query: str, top_k: int) -> dict:
        """Sync any new Excel rows and return matching emails from FAISS."""
        sync_info = self.excel_sync.sync_if_changed()
        results = self.vector_store.search(query, top_k)
        return {
            "query": query,
            "synced_new_emails": sync_info["new_emails"],
            "results": results,
        }

    def ask(self, question: str, top_k: int) -> dict:
        """Sync new Excel rows, retrieve context emails, and generate an answer."""
        sync_info = self.excel_sync.sync_if_changed()
        results = self.vector_store.search(question, top_k)
        if not results:
            return {
                "question": question,
                "answer": "No indexed emails are available yet.",
                "synced_new_emails": sync_info["new_emails"],
                "sources": [],
            }

        context_blocks = []
        for i, item in enumerate(results, start=1):
            email = item["email"]
            context_blocks.append(
                f"[Email {i}]\n"
                f"Subject: {email.get('Subject', '')}\n"
                f"Sender: {email.get('Sender', '')}\n"
                f"Date: {email.get('ReceivedDate', '')}\n"
                f"Preview: {email.get('Preview', '')}"
            )
        context = "\n\n".join(context_blocks)

        answer = self.client.chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Emails:\n{context}\n\nQuestion: {question}"},
            ]
        )
        return {
            "question": question,
            "answer": answer,
            "synced_new_emails": sync_info["new_emails"],
            "sources": results,
        }
