"""Problems with a document that retrying will not fix."""

from __future__ import annotations


class DocumentError(Exception):
    """A permanent failure with a stable code and a message for the person who uploaded it."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
