from abc import ABC, abstractmethod
from collections.abc import Sequence
import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

SchemaT = TypeVar("SchemaT", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)


class LLMProviderError(Exception):
    """Base error raised by internal LLM providers without leaking secrets."""

    retryable: bool = False

    def __init__(self, message: str, *, category: str = "provider_error", retryable: bool | None = None) -> None:
        super().__init__(message)
        self.category = category
        if retryable is not None:
            self.retryable = retryable


class ProviderConfigError(LLMProviderError):
    """Missing or invalid credentials/configuration; do not retry."""

    retryable = False

    def __init__(self, message: str = "Provider is not configured.") -> None:
        super().__init__(message, category="config_error", retryable=False)


class ProviderTimeoutError(LLMProviderError):
    """Provider request exceeded timeout."""

    retryable = True

    def __init__(self, message: str = "Provider request timed out.") -> None:
        super().__init__(message, category="timeout", retryable=True)


class ProviderRateLimitError(LLMProviderError):
    """Provider returned HTTP 429 rate-limit."""

    retryable = True

    def __init__(self, message: str = "Provider rate limit exceeded.") -> None:
        super().__init__(message, category="rate_limit", retryable=True)


class ProviderUnavailableError(LLMProviderError):
    """Provider unreachable or returned transient 5xx."""

    def __init__(
        self,
        message: str = "Provider unavailable.",
        *,
        retryable: bool = True,
        category: str = "unavailable",
    ) -> None:
        super().__init__(message, category=category, retryable=retryable)


class ProviderInvalidOutputError(LLMProviderError):
    """Provider returned non-JSON or schema-invalid structured output."""

    retryable = True

    def __init__(self, message: str = "Provider returned invalid structured output.") -> None:
        super().__init__(message, category="invalid_output", retryable=True)


class LLMProvider(ABC):
    """Provider-independent contract for structured JSON generation."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Internal log-only identifier (never surfaced to frontend or API)."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials/endpoint configuration exist."""

    @abstractmethod
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        """Generate a validated Pydantic response matching response_schema."""


def redact_secrets(text: str, secrets: Sequence[str | None]) -> str:
    """Scrub any credential substrings before logging."""
    redacted = text
    for secret in secrets:
        if secret and len(secret) >= 4:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    match = _CODE_FENCE_RE.match(cleaned)
    if match:
        return match.group(1).strip()
    return cleaned


def parse_structured_output(raw_text: str, response_schema: type[SchemaT]) -> SchemaT:
    """Parse raw JSON text and validate strictly against response_schema."""
    if not raw_text or not raw_text.strip():
        raise ProviderInvalidOutputError("Provider returned an empty response.")

    cleaned = strip_json_fences(raw_text)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ProviderInvalidOutputError("Provider returned malformed JSON.") from exc

    if not isinstance(payload, dict):
        raise ProviderInvalidOutputError("Provider structured output must be a JSON object.")

    try:
        return response_schema.model_validate(payload)
    except ValidationError as exc:
        raise ProviderInvalidOutputError(f"Provider JSON failed schema validation ({exc.error_count()} errors).") from exc


_STRIPPED_SCHEMA_KEYS = {
    "$defs",
    "title",
    "default",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "pattern",
    "format",
}


def inline_json_schema_refs(schema: dict) -> dict:
    """Resolve JSON Schema $defs/$ref and strip unsupported/state-heavy keys for LLM structured output."""
    defs = dict(schema.get("$defs") or {})

    def _resolve(node: object, stack: frozenset[str] = frozenset()) -> object:
        if isinstance(node, list):
            return [_resolve(item, stack) for item in node]
        if not isinstance(node, dict):
            return node

        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            def_name = ref.split("/", 2)[-1]
            if def_name in defs and def_name not in stack:
                merged = dict(defs[def_name])
                for k, v in node.items():
                    if k != "$ref":
                        merged[k] = v
                return _resolve(merged, stack | {def_name})

        cleaned: dict = {}
        for key, value in node.items():
            if key in _STRIPPED_SCHEMA_KEYS:
                continue
            if key == "properties" and isinstance(value, dict):
                cleaned["properties"] = {
                    prop_name: _resolve(prop_schema, stack)
                    for prop_name, prop_schema in value.items()
                }
            else:
                cleaned[key] = _resolve(value, stack)
        return cleaned

    resolved = _resolve(schema)
    assert isinstance(resolved, dict)
    return resolved
