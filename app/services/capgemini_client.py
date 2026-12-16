import logging

from fastapi import HTTPException
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
import openai

logger = logging.getLogger("smartmail.capgemini")
TRANSIENT_ERRORS = (
    openai.APIConnectionError,
    openai.APITimeoutError,
    openai.RateLimitError,
    openai.InternalServerError,
)


class CapgeminiClient:
    """LangChain model factory and wrapper for Capgemini Generative Engine."""

    def __init__(
        self,
        api_base: str,
        api_key: str,
        embedding_model: str,
        embedding_dimension: int,
        chat_model: str,
        chat_fallback_model: str = "",
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise RuntimeError("CAPGEMINI_API_KEY must be configured.")

        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.embedding_model = embedding_model
        self.embedding_dimension = embedding_dimension
        self.chat_model = chat_model
        self.chat_fallback_model = chat_fallback_model
        self.max_retries = max_retries

        # check_embedding_ctx_length=False ensures plain text strings are sent to OpenAI-compatible gateways.
        self.embeddings = OpenAIEmbeddings(
            model=embedding_model,
            api_key=api_key,
            base_url=self.api_base,
            check_embedding_ctx_length=False,
            max_retries=max_retries,
            timeout=30,
        )

        primary_llm = ChatOpenAI(
            model=chat_model,
            api_key=api_key,
            base_url=self.api_base,
            temperature=0.2,
            max_tokens=1024,
            max_retries=0,
            timeout=30,
        ).with_retry(
            retry_if_exception_type=TRANSIENT_ERRORS,
            stop_after_attempt=max_retries + 1,
        )

        if chat_fallback_model and chat_fallback_model != chat_model:
            fallback_llm = ChatOpenAI(
                model=chat_fallback_model,
                api_key=api_key,
                base_url=self.api_base,
                temperature=0.2,
                max_tokens=1024,
                max_retries=1,
                timeout=30,
            )
            self.chat_runnable: Runnable = primary_llm.with_fallbacks([fallback_llm])
        else:
            self.chat_runnable = primary_llm

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings via LangChain OpenAIEmbeddings and verify dimensions."""
        try:
            vectors = self.embeddings.embed_documents(texts)
        except openai.OpenAIError as exc:
            logger.error("Embedding API error: %s", exc)
            raise HTTPException(
                status_code=502,
                detail="Upstream embedding service returned an error.",
            ) from exc

        if len(vectors) != len(texts) or any(
            len(vec) != self.embedding_dimension for vec in vectors
        ):
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Embedding dimensions do not match expected {self.embedding_dimension}."
                ),
            )
        return vectors
