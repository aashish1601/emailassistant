import logging
import re

from fastapi import HTTPException
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import (
    Runnable,
    RunnableBranch,
    RunnableLambda,
    RunnableParallel,
    RunnablePassthrough,
)
import openai

from app.services.capgemini_client import CapgeminiClient
from app.services.excel_sync import ExcelSyncService
from app.services.vector_store import EmailVectorStore, documents_to_sources

logger = logging.getLogger("smartmail.rag")

SYSTEM_PROMPT = (
    "You are SmartMail AI, a concise executive email assistant. Answer the user's question "
    "using only the provided email excerpts.\n"
    "- Ignore boilerplate security warnings (such as 'This mail has been sent from an external source').\n"
    "- Do NOT use Markdown formatting characters such as #, ##, **, *, or backticks.\n"
    "- Use clean plain text with short section labels (for example, 'Summary:'), numbered items (1., 2., ...), "
    "and indented hyphen bullets (- ) for details like From, Date, and Key Point.\n"
    "- When listing multiple emails, keep them strictly in chronological order (most recent first).\n"
    "- If the answer is not present in the emails, state that clearly."
)

RECENCY_SUMMARY_PATTERN = re.compile(
    r"^\s*(?:please\s+)?(?:(?:summarize|list|show|give\s+me|what\s+are)\s+)?(?:my\s+|the\s+)?(?:latest|recent|newest|last\s+\d*)(?:\s+few)?\s+emails?\s*[.?!]*\s*$|^\s*(?:please\s+)?summarize\s+(?:my\s+|the\s+)?emails?\s*[.?!]*\s*$",
    re.IGNORECASE,
)


def is_recent_summary_query(query: str) -> bool:
    """Return True when the prompt asks broadly for the latest or recent emails."""
    return bool(RECENCY_SUMMARY_PATTERN.search(query))


def format_documents_for_prompt(docs: list[Document]) -> str:
    """Format retrieved LangChain Documents into numbered context blocks."""
    return "\n\n".join(
        f"[Email {i}]\n{doc.page_content}" for i, doc in enumerate(docs, start=1)
    )


class RagService:
    """LangChain LCEL RAG orchestrator over FAISS email retrieval and Capgemini chat."""

    def __init__(
        self,
        vector_store: EmailVectorStore,
        excel_sync: ExcelSyncService,
        client: CapgeminiClient,
    ) -> None:
        self.vector_store = vector_store
        self.excel_sync = excel_sync
        self.client = client
        self.prompt = ChatPromptTemplate.from_messages(
            [
                ("system", SYSTEM_PROMPT),
                ("human", "Emails:\n{context}\n\nQuestion: {question}"),
            ]
        )

    def build_rag_chain(self, top_k: int) -> Runnable:
        """Build an LCEL RAG chain with recency/semantic routing and LLM generation."""
        retriever = RunnableBranch(
            (
                is_recent_summary_query,
                RunnableLambda(lambda _: self.vector_store.retrieve_recent_documents(top_k)),
            ),
            RunnableLambda(lambda query: self.vector_store.retrieve_documents(query, top_k)),
        )

        llm_generation = (
            {
                "context": lambda payload: format_documents_for_prompt(payload["docs"]),
                "question": lambda payload: payload["question"],
            }
            | self.prompt
            | self.client.chat_runnable
            | StrOutputParser()
        )

        answer_branch = RunnableBranch(
            (
                lambda payload: not payload["docs"],
                RunnableLambda(lambda _: "No indexed emails are available yet."),
            ),
            llm_generation,
        )

        return (
            RunnableParallel(docs=retriever, question=RunnablePassthrough())
            | RunnablePassthrough.assign(answer=answer_branch)
        )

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
        """Sync new Excel rows and execute the LCEL RAG chain."""
        sync_info = self.excel_sync.sync_if_changed()
        rag_chain = self.build_rag_chain(top_k)

        try:
            result = rag_chain.invoke(question)
        except HTTPException:
            raise
        except openai.OpenAIError as exc:
            logger.error("LangChain chat invocation failed: %s", exc)
            raise HTTPException(
                status_code=502,
                detail="Upstream chat service returned an error.",
            ) from exc

        answer = str(result.get("answer", "")).strip()
        if not answer:
            raise HTTPException(
                status_code=502,
                detail="Upstream chat service returned an empty answer.",
            )

        return {
            "question": question,
            "answer": answer,
            "synced_new_emails": sync_info["new_emails"],
            "sources": documents_to_sources(result.get("docs", [])),
        }
