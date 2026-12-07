"""Custom domain exceptions for the evaluation pipeline."""


class AllProvidersFailedError(Exception):
    """Raised when every LLM provider in the chain fails.

    Treated by the pipeline as a temporary condition: pause the job so it
    can be resumed later without losing completed criteria.
    """

    def __init__(self, errors: dict[str, str] | None = None):
        self.errors = errors or {}
        detail = "; ".join(f"{k}: {v}" for k, v in self.errors.items())
        super().__init__(f"All LLM providers failed. {detail}".strip())
