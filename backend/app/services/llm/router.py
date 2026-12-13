import logging
import time

from app.config import Settings, get_settings
from app.services.llm.base import (
    LLMProvider,
    LLMProviderError,
    ProviderConfigError,
    ProviderUnavailableError,
    SchemaT,
    redact_secrets,
)
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)


class LLMRouter:
    """Ordered provider failover with bounded retries and zero secret leakage."""

    def __init__(
        self,
        providers: list[LLMProvider],
        *,
        max_retries: int = 1,
        retry_delay_seconds: float = 0.0,
        enabled: bool = True,
        secret_values: tuple[str | None, ...] = (),
    ) -> None:
        self._providers = providers
        self._max_retries = min(3, max(0, int(max_retries)))
        self._retry_delay_seconds = max(0.0, float(retry_delay_seconds))
        self._enabled = enabled
        self._secret_values = secret_values

    def has_configured_provider(self) -> bool:
        return self._enabled and any(p.is_configured() for p in self._providers)

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        if not self._enabled:
            raise ProviderConfigError("LLM generation is disabled by configuration.")

        configured = [p for p in self._providers if p.is_configured()]
        if not configured:
            raise ProviderConfigError("No LLM provider is configured.")

        last_error: LLMProviderError | None = None
        for provider in configured:
            attempts = self._max_retries + 1
            for attempt in range(1, attempts + 1):
                try:
                    return provider.generate_structured(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        response_schema=response_schema,
                    )
                except LLMProviderError as exc:
                    last_error = exc
                    safe_msg = redact_secrets(str(exc), self._secret_values)
                    logger.warning(
                        "LLM provider '%s' failed (category=%s, attempt=%d/%d): %s",
                        provider.name,
                        exc.category,
                        attempt,
                        attempts,
                        safe_msg,
                    )
                    if not exc.retryable or attempt >= attempts:
                        break
                    if self._retry_delay_seconds > 0:
                        time.sleep(self._retry_delay_seconds * attempt)

        raise ProviderUnavailableError(
            "All configured LLM providers failed to generate valid insights.",
            retryable=False,
        ) from last_error


def build_default_llm_router(settings: Settings | None = None) -> LLMRouter:
    """Build [GeminiProvider, OllamaProvider] failover router from environment settings."""
    cfg = settings or get_settings()
    providers: list[LLMProvider] = [
        GeminiProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.gemini_model,
            base_url=cfg.gemini_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        ),
        OllamaProvider(
            base_url=cfg.ollama_base_url,
            model=cfg.ollama_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            connect_timeout_seconds=cfg.ollama_connect_timeout_seconds,
        ),
    ]
    return LLMRouter(
        providers,
        max_retries=max(cfg.llm_max_retries, 2),
        retry_delay_seconds=1.2,
        enabled=cfg.llm_enabled,
        secret_values=(cfg.gemini_api_key,),
    )
