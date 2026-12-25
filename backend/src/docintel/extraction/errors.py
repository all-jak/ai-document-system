"""What can go wrong with the AI model, in words for a person."""

from __future__ import annotations


class AiError(Exception):
    """The AI model gave no answer that can be used."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        temporary: bool = False,
        always: bool = False,
        wait: float = 0,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.temporary = temporary
        """Whether waiting helps."""
        self.wait = wait
        """Seconds for which the provider wants to be left alone."""
        self.always = always
        """Whether every question ends like this until somebody has changed something."""
