"""The pieces of text that search works on.

Words are split and compared here and not in PostgreSQL, whose own rules for letters
and upper case depend on the locale the server was set up with.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from docintel.db.models import Record
from docintel.domain.invoice import DocumentType
from docintel.domain.validation import plain_amount

LONGEST = 450
"""Characters per piece. The embedding model reads about 128 tokens and ignores the rest."""
LONGEST_WORD = 100
LONGEST_SENTENCE = 5000

_WORD = re.compile(r"[^\W_]+")
_NAMES = {
    DocumentType.INVOICE: "Invoice",
    DocumentType.CREDIT_NOTE: "Credit note",
    DocumentType.RECEIPT: "Receipt",
    DocumentType.LEDGER_ENTRY: "Ledger entry",
}


@dataclass(frozen=True, slots=True)
class Token:
    word: str
    """Without case and accents."""
    start: int
    end: int


def tokens(text: str) -> list[Token]:
    """The words and numbers of a text, and where they stand in it."""
    return [
        Token(_plain(match.group())[:LONGEST_WORD], match.start(), match.end())
        for match in _WORD.finditer(text)
    ]


def _plain(word: str) -> str:
    if word.isascii():
        return word.lower()
    letters = unicodedata.normalize("NFD", word.casefold())
    return unicodedata.normalize(
        "NFC", "".join(letter for letter in letters if not unicodedata.combining(letter))
    )


def tidy(text: str) -> str:
    """Join what files store in parts: letters with separate accents, and ligatures."""
    return unicodedata.normalize("NFKC", text)


def for_index(text: str, *extra: str) -> str:
    """The words of a text with their positions, as PostgreSQL writes a ``tsvector``."""
    words = [token.word for part in (text, *extra) for token in tokens(part)]
    return " ".join(f"'{word}':{position}" for position, word in enumerate(words, 1))


def split(text: str, longest: int = LONGEST) -> list[str]:
    """Cut a page into pieces, at line ends where possible."""
    pieces: list[str] = []
    current = ""
    for line in tidy(text).splitlines():
        line = " ".join(line.split())
        while len(line) > longest:
            cut = line.rfind(" ", 0, longest)
            cut = cut if cut > 0 else longest
            pieces += [current] if current else []
            current = ""
            pieces.append(line[:cut])
            line = line[cut:].strip()
        if line and current and len(current) + len(line) + 1 > longest:
            pieces.append(current)
            current = line
        elif line:
            current = f"{current}\n{line}" if current else line
    return [*pieces, current] if current else pieces


def describe(record: Record) -> str:
    """A record in one sentence, so that all of its words can be found together. What was
    bought stands in a line of its own."""
    text = _NAMES[record.document_type]
    if record.invoice_number:
        text += f" {record.invoice_number}"
    if record.supplier_name:
        text += f" from {record.supplier_name}"
    if record.customer_name:
        text += f" to {record.customer_name}"
    if record.invoice_date:
        text += f", {record.invoice_date:%d %B %Y}"
    if record.total is not None:
        text += f", total {plain_amount(record.total)} {record.currency or ''}".rstrip()
    return tidy(f"{text}.\n{'; '.join(goods(record))}".strip())[:LONGEST_SENTENCE]


def goods(record: Record) -> list[str]:
    """The different things that were bought. They are the part of an invoice that has a
    meaning to search for: names, dates and amounts would make all invoices look alike."""
    named = (tidy(line.description) for line in record.lines if line.description)
    return list(dict.fromkeys(named))
