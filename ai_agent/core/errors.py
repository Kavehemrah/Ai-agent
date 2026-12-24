"""Errors exposed by the provider-neutral runtime."""


class AgentError(Exception):
    """Base exception for expected agent failures."""


class ProviderError(AgentError):
    """A provider failure with retry metadata."""

    def __init__(
        self,
        message: str,
        *,
        transient: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.transient = transient
        self.retry_after = retry_after


class ConversationCancelled(AgentError):
    """Raised when a conversation is cancelled before a provider call."""
