class ProviderError(Exception):
    """base error raised by an ai provider."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message


class ProviderUnavailableError(ProviderError):
    """the provider cannot run: model not installed, server down, missing key or package.

    callers must surface this to the user. they must never fall back to a different
    (possibly paid) provider on their own.
    """


class ProviderOutputError(ProviderError):
    """the provider ran but produced output that failed validation."""
