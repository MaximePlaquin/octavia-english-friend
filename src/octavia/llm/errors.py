"""Provider-neutral LLM errors. Adapters translate their own exceptions into these."""


class LLMError(Exception):
    """Base class. `retryable` says whether trying again could help."""

    retryable = False


class LLMTimeout(LLMError):
    retryable = True


class LLMRateLimited(LLMError):
    retryable = True

    def __init__(self, message: str = "", retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class LLMUnavailable(LLMError):
    """Network error or 5xx/overloaded on the provider side."""

    retryable = True


class LLMBadRequest(LLMError):
    """Our request is wrong (400/404/422): retrying would fail the same way."""


class LLMAuthError(LLMError):
    """Missing/invalid API key or no permission (401/403)."""


class BudgetExceeded(Exception):
    """Raised by the gateway when a call would exceed a € cap. No provider call is made."""
