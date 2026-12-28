"""Deciding when two invoice numbers or company names mean the same thing."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from rapidfuzz import fuzz

LONGEST_KEY = 500
"""In characters. An entry of an index in PostgreSQL has room for about 2,700 bytes, and a
character can take four of them."""

_LOOKALIKES = str.maketrans("OQILSBZG", "00115826")
_LEGAL_FORMS = frozenset(
    [
        "ab",
        "ag",
        "aps",
        "as",
        "bhd",
        "bv",
        "bvba",
        "co",
        "company",
        "corp",
        "corporation",
        "cv",
        "eireli",
        "eood",
        "eurl",
        "gbr",
        "gmbh",
        "inc",
        "incorporated",
        "kft",
        "kg",
        "kgaa",
        "kk",
        "lda",
        "limited",
        "llc",
        "llp",
        "lp",
        "ltd",
        "ltda",
        "mbh",
        "nv",
        "nyrt",
        "ohg",
        "oy",
        "oyj",
        "plc",
        "private",
        "pte",
        "pty",
        "pvt",
        "sa",
        "sarl",
        "sas",
        "sasu",
        "sau",
        "scom",
        "scoop",
        "scp",
        "sdn",
        "selarl",
        "sl",
        "sll",
        "slne",
        "slp",
        "slu",
        "snc",
        "spa",
        "srl",
        "srls",
        "sro",
        "sti",
        "uab",
        "ug",
        "vof",
        "zrt",
    ]
)
_AT_THE_END = frozenset({"asa", "eg", "ek", "ev", "na", "se"})
"""Legal forms that are also ordinary words or initials in front of a name."""
_SHORTEST_IN_ADDRESS = 4
"""A shorter beginning of a name, such as "the", says nothing about an address."""
_SPELLED_OUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "å": "aa", "ø": "oe", "æ": "ae"})
"""How web addresses write the letters that they can't take."""
_PARTS = re.compile(r"[^\W\d_]+|\d+")
_INITIALS = re.compile(r"\b(?:\w\.){2,}\w?|\b(?:\w\. ){1,3}\w\.$|\b[a-z][./][a-z](?=\.?$)", re.I)
"""A legal form in single letters: "s.r.l.", "S. A.", "A/S"."""


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def number_key(number: str | None) -> str | None:
    """An invoice number reduced to its letters and digits, for exact matching."""
    key = "".join(char for char in _plain(number or "").upper() if char.isalnum())
    return key[:LONGEST_KEY] or None


def loose_number_key(number: str | None) -> str | None:
    """Like :func:`number_key`, with characters that OCR confuses folded together."""
    key = number_key(number)
    return key.translate(_LOOKALIKES) if key else None


def number_parts(number: str | None) -> list[str]:
    """The words and the numbers in an invoice number, without the zeros in front of them."""
    return [part.lstrip("0") or "0" for part in _PARTS.findall(_plain(number or "").upper())]


def is_cut_short(one: str | None, other: str | None) -> bool:
    """Whether two numbers may be the same one, written without its beginning: "815" for
    "RE-2026-0815" or "12345" for "0012345".

    Ledgers leave out what all numbers have in common, and Excel takes away zeros.
    """
    fewer, more = sorted((number_parts(one), number_parts(other)), key=len)
    return any(part.isdigit() for part in fewer) and more[len(more) - len(fewer) :] == fewer


def _join_initials(name: str) -> str:
    return _INITIALS.sub(lambda match: re.sub(r"[./ ]", "", match.group()), name)


def _words(name: str) -> list[str]:
    text = _plain(name).casefold().replace("&", " and ")
    return re.sub(r"[^\w\s]", " ", _join_initials(text.strip())).split()


@lru_cache(maxsize=20_000)
def company_key(name: str | None) -> str | None:
    """A company name without case, accents, punctuation or legal form."""
    words = _words(name or "")
    while len(words) > 1 and words[-1] in _AT_THE_END:
        words.pop()
    significant = [word for word in words if word not in _LEGAL_FORMS] or words
    if len(significant) > 1 and significant[-1] == "and":  # "Weber GmbH & Co. KG"
        significant.pop()
    return " ".join(significant)[:LONGEST_KEY] or None


@lru_cache(maxsize=20_000)
def company_similarity(left: str | None, right: str | None) -> float:
    """How likely two names are the same company, from 0 to 1."""
    left_key, right_key = company_key(left), company_key(right)
    if not left_key or not right_key:
        return 0.0
    return max(fuzz.ratio(left_key, right_key), fuzz.token_sort_ratio(left_key, right_key)) / 100


def is_shortened(one: str | None, other: str | None) -> bool:
    """Whether one of two names lacks words of the other: "Oakline" for "Oakline Paper Ltd"."""
    fewer, more = sorted(({*(company_key(name) or "").split()} for name in (one, other)), key=len)
    return bool(fewer) and fewer < more


def is_in_address(name: str | None, domain: str) -> bool:
    """Whether the domain of a mailbox or a website carries a company's name, as
    "tropealovato.example" does that of "Tropea-Lovato s.r.l."."""
    # The ending, such as "com", names nobody.
    labels = ["".join(filter(str.isalnum, _plain(label).casefold())) for label in domain.split(".")]
    for spelled in (name or "", (name or "").casefold().translate(_SPELLED_OUT)):
        words = (company_key(spelled) or "").split()
        starts = {"".join(words[:count]) for count in range(1, len(words) + 1)}
        whole = "".join(words)
        for label in labels[:-1]:
            if len(label) >= _SHORTEST_IN_ADDRESS and label in starts:
                return True
            if len(whole) >= _SHORTEST_IN_ADDRESS and label.startswith(whole):
                return True
    return False


def is_same_name(left: str | None, right: str | None) -> bool:
    """Whether two names are written alike, although one may lack its legal form.

    "Acme" can be "Acme Ltd". That and "Acme GmbH" are two companies of one group.
    """
    if not left or not right or company_key(left) != company_key(right):
        return False
    forms = [{*_words(name)} & (_LEGAL_FORMS | _AT_THE_END) for name in (left, right)]
    return forms[0] == forms[1] or not all(forms)
