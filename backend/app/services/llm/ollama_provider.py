import httpx

from app.services.llm.base import (
    LLMProvider,
    ProviderConfigError,
    ProviderInvalidOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    SchemaT,
    inline_json_schema_refs,
    parse_structured_output,
)


class OllamaProvider(LLMProvider):
    """Optional local Ollama adapter; skips quickly when unreachable."""

    def __init__(
        self,
        *,
        base_url: str | None,
        model: str | None,
        timeout_seconds: float = 30.0,
        connect_timeout_seconds: float = 1.5,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.strip().rstrip("/") if base_url and base_url.strip() else None
        self._model = model.strip() if model and model.strip() else None
        self._timeout_seconds = max(1.0, float(timeout_seconds))
        self._connect_timeout_seconds = max(0.2, float(connect_timeout_seconds))
        self._injected_client = client

    @property
    def name(self) -> str:
        return "ollama"

    def is_configured(self) -> bool:
        return bool(self._base_url and self._model)

    def _build_client(self) -> tuple[httpx.Client, bool]:
        if self._injected_client is not None:
            return self._injected_client, False
        timeout = httpx.Timeout(self._timeout_seconds, connect=self._connect_timeout_seconds)
        return httpx.Client(timeout=timeout), True

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        if not self.is_configured():
            raise ProviderConfigError("Secondary local LLM provider is not configured.")

        url = f"{self._base_url}/api/chat"
        payload = {
            "model": self._model,
            "stream": False,
            "format": inline_json_schema_refs(response_schema.model_json_schema()),
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        client, should_close = self._build_client()
        try:
            response = client.post(url, json=payload)
        except httpx.ConnectTimeout as exc:
            raise ProviderUnavailableError(
                "Secondary local LLM provider connection timed out.",
                retryable=False,
                category="connect_error",
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Secondary local LLM provider timed out.") from exc
        except httpx.ConnectError as exc:
            raise ProviderUnavailableError(
                "Secondary local LLM provider is not running.",
                retryable=False,
                category="connect_error",
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError("Secondary local LLM network request failed.") from exc
        finally:
            if should_close:
                client.close()

        if response.status_code == 404:
            raise ProviderConfigError("Secondary local LLM model is unavailable.")
        if response.status_code == 429:
            raise ProviderRateLimitError("Secondary local LLM provider is busy.")
        if response.status_code >= 500:
            raise ProviderUnavailableError(
                f"Secondary local LLM provider returned HTTP {response.status_code}.",
                retryable=True,
            )
        if response.status_code >= 400:
            raise ProviderInvalidOutputError(
                f"Secondary local LLM provider rejected request with HTTP {response.status_code}."
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderInvalidOutputError("Secondary local LLM returned non-JSON envelope.") from exc

        message = body.get("message") if isinstance(body, dict) else None
        raw_text = str(message.get("content", "")).strip() if isinstance(message, dict) else ""
        return parse_structured_output(raw_text, response_schema)
