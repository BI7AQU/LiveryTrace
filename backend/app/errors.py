class ProviderError(RuntimeError):
    """Upstream data source failed. `status` is an HTTP-ish code for the UI."""

    def __init__(self, provider: str, message: str, status: int | None = None):
        self.provider = provider
        self.status = status
        super().__init__(f"[{provider}] {message}")


class NotFound(RuntimeError):
    pass
