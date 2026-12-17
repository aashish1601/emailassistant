from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
import openai

TRANSIENT_ERRORS = (
    openai.APIConnectionError,
    openai.APITimeoutError,
    openai.RateLimitError,
    openai.InternalServerError,
)


class CapgeminiClient:
    """LangChain model factory for Capgemini Generative Engine."""

    def __init__(
        self,
        api_base: str,
        api_key: str,
        embedding_model: str,
        chat_model: str,
        chat_fallback_model: str = "",
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise RuntimeError("CAPGEMINI_API_KEY must be configured.")

        self.api_base = api_base.rstrip("/")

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
