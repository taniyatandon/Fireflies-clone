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


class GeminiProvider(LLMProvider):
    """Google Gemini REST adapter using structured JSON output."""

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "gemini-3.5-flash-lite",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key and api_key.strip() else None
        self._model = model.strip() if model and model.strip() else "gemini-3.5-flash-lite"
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = max(1.0, float(timeout_seconds))
        self._injected_client = client

    @property
    def name(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return bool(self._api_key and self._model)

    def _build_client(self) -> tuple[httpx.Client, bool]:
        if self._injected_client is not None:
            return self._injected_client, False
        timeout = httpx.Timeout(self._timeout_seconds, connect=min(5.0, self._timeout_seconds))
        return httpx.Client(timeout=timeout), True

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        if not self.is_configured():
            raise ProviderConfigError("Primary LLM provider credentials are not configured.")

        url = f"{self._base_url}/models/{self._model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key or "",
        }
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseJsonSchema": inline_json_schema_refs(response_schema.model_json_schema()),
            },
        }

        client, should_close = self._build_client()
        try:
            response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Primary LLM provider timed out.") from exc
        except httpx.ConnectError as exc:
            raise ProviderUnavailableError(
                "Primary LLM provider connection failed.",
                retryable=False,
                category="connect_error",
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError("Primary LLM network request failed.") from exc
        finally:
            if should_close:
                client.close()

        if response.status_code in {401, 403}:
            raise ProviderConfigError("Primary LLM provider rejected credentials.")
        if response.status_code == 429:
            raise ProviderRateLimitError("Primary LLM provider rate limited the request.")
        if response.status_code >= 500:
            raise ProviderUnavailableError(
                f"Primary LLM provider returned HTTP {response.status_code}.",
                retryable=True,
            )
        if response.status_code >= 400:
            raise ProviderInvalidOutputError(
                f"Primary LLM provider rejected request with HTTP {response.status_code}."
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderInvalidOutputError("Primary LLM provider returned non-JSON envelope.") from exc

        candidates = body.get("candidates") if isinstance(body, dict) else None
        if not isinstance(candidates, list) or not candidates:
            raise ProviderInvalidOutputError("Primary LLM response contained no candidates.")

        parts = (candidates[0].get("content") or {}).get("parts") if isinstance(candidates[0], dict) else None
        if not isinstance(parts, list) or not parts:
            raise ProviderInvalidOutputError("Primary LLM response contained no content parts.")

        raw_text = "".join(
            str(part.get("text", "")) for part in parts if isinstance(part, dict)
        ).strip()
        return parse_structured_output(raw_text, response_schema)
