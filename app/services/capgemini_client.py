import json
import logging
import time
import urllib.error
import urllib.request

from fastapi import HTTPException
import numpy as np

logger = logging.getLogger("smartmail.capgemini")
TRANSIENT_HTTP_CODES = {502, 503, 504}


class CapgeminiClient:
    """HTTP client for Capgemini Generative Engine embedding and chat endpoints."""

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
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.embedding_model = embedding_model
        self.embedding_dimension = embedding_dimension
        self.chat_model = chat_model
        self.chat_fallback_model = chat_fallback_model
        self.max_retries = max_retries

    def _post_json(self, path: str, payload_dict: dict, service_label: str) -> dict:
        """Send an authenticated POST request with brief retry on transient 5xx/network blips."""
        if not self.api_key:
            raise HTTPException(
                status_code=500,
                detail=f"{service_label} service is not configured.",
            )

        payload = json.dumps(payload_dict).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(
                f"{self.api_base}{path}",
                data=payload,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                logger.error(
                    "%s API HTTP %s (attempt %d/%d): %s",
                    service_label,
                    exc.code,
                    attempt + 1,
                    self.max_retries + 1,
                    err_body,
                )
                if exc.code in TRANSIENT_HTTP_CODES and attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise HTTPException(
                    status_code=502,
                    detail=f"Upstream {service_label.lower()} service returned an error.",
                ) from exc
            except urllib.error.URLError as exc:
                logger.error(
                    "%s API connection failed (attempt %d/%d): %s",
                    service_label,
                    attempt + 1,
                    self.max_retries + 1,
                    exc,
                )
                if attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to reach upstream {service_label.lower()} service.",
                ) from exc
            except json.JSONDecodeError as exc:
                logger.error("%s API returned invalid JSON: %s", service_label, exc)
                raise HTTPException(
                    status_code=502,
                    detail=f"Unexpected response from upstream {service_label.lower()} service.",
                ) from exc

        raise HTTPException(
            status_code=502,
            detail=f"Failed to reach upstream {service_label.lower()} service.",
        )

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Generate float32 embeddings and verify output shape matches configuration."""
        body = self._post_json(
            "/embeddings",
            {"model": self.embedding_model, "input": texts},
            "Embedding",
        )

        data = body.get("data")
        if not isinstance(data, list) or len(data) != len(texts):
            logger.error("Unexpected embedding response keys: %s", list(body.keys()))
            raise HTTPException(
                status_code=502,
                detail="Unexpected response from upstream embedding service.",
            )

        items = sorted(data, key=lambda item: item["index"])
        embeddings = np.array([item["embedding"] for item in items], dtype=np.float32)

        expected_shape = (len(texts), self.embedding_dimension)
        if embeddings.ndim != 2 or embeddings.shape != expected_shape:
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Embedding shape {embeddings.shape} does not match expected "
                    f"{expected_shape}."
                ),
            )

        return embeddings

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> str:
        """Generate a chat response, falling back to chat_fallback_model on transient 502s."""
        models_to_try = [self.chat_model]
        if self.chat_fallback_model and self.chat_fallback_model != self.chat_model:
            models_to_try.append(self.chat_fallback_model)

        last_error: HTTPException | None = None
        for idx, model_name in enumerate(models_to_try):
            try:
                body = self._post_json(
                    "/chat/completions",
                    {
                        "model": model_name,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "messages": messages,
                    },
                    "Chat",
                )
                choices = body.get("choices")
                if not isinstance(choices, list) or not choices:
                    raise HTTPException(
                        status_code=502,
                        detail="Unexpected response from upstream chat service.",
                    )
                content = choices[0].get("message", {}).get("content")
                if not isinstance(content, str) or not content.strip():
                    raise HTTPException(
                        status_code=502,
                        detail="Upstream chat service returned an empty answer.",
                    )
                return content.strip()
            except HTTPException as exc:
                last_error = exc
                if idx + 1 < len(models_to_try):
                    logger.warning(
                        "Primary chat model '%s' failed (%s); falling back to '%s'.",
                        model_name,
                        exc.detail,
                        models_to_try[idx + 1],
                    )
                    continue
                raise

        raise last_error or HTTPException(
            status_code=502,
            detail="Upstream chat service failed.",
        )
