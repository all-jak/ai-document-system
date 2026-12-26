"""Reading money amounts as they are printed.

The hard part is the decimal mark. ``1.234`` is one thousand two hundred and
thirty-four in Germany and a little over one in the US. The shape of a single
number often cannot settle it, so callers first learn the mark from every amount
in the document (:func:`decimal_mark`) and then pass it to :func:`parse_amount`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from decimal import Decimal
from functools import lru_cache

from docintel.domain.currency import CURRENCY_CODES, SIGNS, in_text

_MINUS = str.maketrans({"\u2212": "-", "\u2013": "-", "\u2012": "-"})
_SPACES = re.compile(r"[\s\u00a0\u202f\u2009\u2007]+")
_LETTERS = [sign for sign in SIGNS if len(sign) == 1 and sign.isascii() and sign.isalpha()]
_LETTER = in_text(_LETTERS)
_IN_FRONT_OF_CENTS = r"(?=\s?[-(]?\s?\d{1,3}(?:[\s.,]?\d{3})*[.,]\d{2}(?!\d))"
"""Only there a letter is a currency. "R 16" is a size."""
_TOUCH_NUMBERS = ("Rp", "Rs", "RM", "kr")
_ABBREVIATIONS = [
    sign for sign in SIGNS if len(sign) > 1 and sign.isalpha() and sign not in _TOUCH_NUMBERS
]
_OTHERS = [sign for sign in SIGNS if sign not in (*_LETTERS, *_ABBREVIATIONS)]
_MARKER = (
    rf"(?:{in_text(CURRENCY_CODES)}|{in_text(_OTHERS)}\.?|@"
    # With nothing between it and a whole number, it is a part of a reference, as in "FR40303".
    rf"|{in_text(_ABBREVIATIONS)}(?:\.|(?!\d+$))|{_LETTER}{_IN_FRONT_OF_CENTS})"
)
_BESIDE = rf"(?:{_MARKER}|{_LETTER})"
"""A currency next to what is known to be an amount."""
_LEADING = re.compile(rf"^{_MARKER}\s*", re.IGNORECASE)
_TRAILING = re.compile(rf"(?<!\s)\s*{_MARKER}$", re.IGNORECASE)
_SIGN = re.compile(r"^(?:\(-\)|-|(?:\(\+\)|\+)(?=.*\d[.,]\d))\s*")
"""A plus is only one in front of cents. "+44" is the start of a telephone number."""
_ENCLOSED = re.compile(rf"^(?:{_MARKER}\s?)?\((.+)\)(?:\s?{_MARKER})?$", re.IGNORECASE)
_CREDIT = re.compile(r"(?<![A-Z])CR\.?$", re.IGNORECASE)
_SIGNED_CURRENCY = re.compile(rf"^(?:(?:\(-\)|-){_BESIDE}|{_BESIDE}(?:\(-\)|-))$")
_NO_CENTS = re.compile(r"(?<=\d)(?:[.,][-\u2014]{1,2}|/[-=])$")
"""The dash of "1.200,-" and "1,200/-" stands for the cents and is no minus sign."""
_IS_MONEY = re.compile(r"\d[.,' ]\d{2,3}(?!\d)")
_BODY = re.compile(r"^(?:\d[\d.,' ]*|[.,]\d+)$")
_GROUPS_OF_THREE = re.compile(r"^\d{1,3}(?:[.,' ]\d{3})+$")
_INDIAN_GROUPS = re.compile(r"^\d{1,2}(?:,\d{2})*,\d{3}$")
_ONE_MARK = re.compile(r"\d{1,3}([.,])\d{3}(?:\1\d{3})*\1\d{2}")

_OPENS = re.compile(rf"\(\s?(?:{_BESIDE}\s?)?$", re.IGNORECASE)
_CLOSES = re.compile(rf"^\s?(?:{_BESIDE}\s?)?\)", re.IGNORECASE)
_MINUS_BEFORE = re.compile(
    rf"(?<![\w-])(?:{_BESIDE}\s?)?(?:\(-\)|-)\s?(?:{_BESIDE}\s?)?$", re.IGNORECASE
)
_MINUS_AFTER = re.compile(r"^(?:-(?!\w)|\s?CR\b)", re.IGNORECASE)

_NUMBER = re.compile(r"(?:\d(?:[\d.,' ]*\d)?|[.,]\d+)(?:[.,]-{1,2}|/[-=])?")
_HARMLESS = re.compile(r"\([^()\d]*\)|(?<=[^\W\d_])-(?=[^\W\d_])")
"""What stands in brackets, and the hyphen of a word."""
_UNCLEAR = re.compile(r"[-()%‰+=<>]|\bCR\b", re.IGNORECASE)

TOO_LARGE = Decimal(10) ** 12
"""Longer numbers are account numbers and barcodes, not money."""


def is_rate(value: Decimal) -> bool:
    """Whether a number can be a tax rate in percent."""
    return 0 <= value <= 100


def unit_of(number: Decimal) -> Decimal:
    """One of its last digit: 0.01 for 12.50 and 1 for 12."""
    exponent = number.as_tuple().exponent
    return Decimal(1).scaleb(min(exponent, 0)) if isinstance(exponent, int) else Decimal(1)


def parse_rate(text: str) -> Decimal | None:
    """There are no thousands in a percentage, so a lone mark is always the decimal mark."""
    bare = text.replace("%", "").strip(" @()[]")
    rate = parse_amount(bare, "," if "," in bare else ".")
    return rate if rate is not None and is_rate(rate) else None


def are_shares(rates: Iterable[Decimal | None]) -> bool:
    """Whether percentages were stored as spreadsheets do it: 20 % as 0.2."""
    known = [rate for rate in rates if rate is not None]
    return any(0 < rate < 1 for rate in known) and all(0 <= rate <= 1 for rate in known)


def _tidy(text: str) -> str:
    return _SPACES.sub(" ", text.translate(_MINUS)).strip()


@lru_cache(maxsize=4096)
def _strip(text: str) -> tuple[str, bool] | None:
    """Return the bare digits-and-separators part and whether it is negative."""
    body = _tidy(text)
    if "*" in body and _IS_MONEY.search(body):
        body = body.strip("* ")  # the mark of a footnote, or a protection against changes
    negative = False
    if credit := _CREDIT.search(body):
        negative, body = True, body[: credit.start()].strip()
    if enclosed := _ENCLOSED.match(body):
        negative, body = True, enclosed[1].strip()
    for _ in range(2):  # the sign may sit on either side of the currency
        if sign := _SIGN.match(body):
            negative, body = negative or "-" in sign[0], body[sign.end() :]
        body = _LEADING.sub("", body)
    body = _NO_CENTS.sub("", _TRAILING.sub("", body))
    if body.endswith("-"):
        negative, body = True, _TRAILING.sub("", body[:-1].strip())
    body = body.replace("\u2019", "'")
    return (body, negative) if _BODY.match(body) else None


def apart(text: str) -> tuple[str, str]:
    """An amount, and the words around it that are more than a well-known sign.

    Nothing is taken apart if there are several numbers, or if it isn't clear whether the amount
    is negative.
    """
    body = _tidy(text)
    numbers = [] if _strip(text) else [*_NUMBER.finditer(body)]
    if len(numbers) != 1:
        return text, ""
    [number] = numbers
    before, after = body[: number.start()], body[number.end() :]
    opening, closing = sign_around(before, after)
    words = " ".join([*before[: len(before) - opening].split(), *after[closing:].split()])
    if _UNCLEAR.search(_HARMLESS.sub("", words)):
        return text, ""
    return f"{'-' * bool(opening or closing)}{number[0]}", words


def is_money(text: str) -> bool:
    """Whether a number has cents or thousands."""
    return _IS_MONEY.search(text) is not None


def is_signed_currency(text: str) -> bool:
    """Whether a word is a minus and a currency that wait for their number, such as "-£"."""
    return bool(_SIGNED_CURRENCY.match(text.translate(_MINUS)))


def sign_around(before: str, after: str) -> tuple[int, int]:
    """How many characters in front of an amount and behind it say that it is negative.

    So do the brackets of "(120.00)", the dashes of "£-120.00", "(-)120.00" and "120.00-" and
    the letters of "120.00 CR".
    """
    before, after = before.translate(_MINUS), after.translate(_MINUS)
    opens, closes = _OPENS.search(before), _CLOSES.match(after)
    if opens and closes:
        return len(opens[0]), len(closes[0])
    minus, behind = _MINUS_BEFORE.search(before), _MINUS_AFTER.match(after)
    if minus:
        return len(minus[0]), 0
    return 0, len(behind[0]) if behind else 0


def is_grouped(whole: str) -> bool:
    """Whether only thousands are set apart in a whole number, if anything is."""
    if whole.isdigit():
        return True
    separators = {char for char in whole if not char.isdigit()}
    return len(separators) == 1 and bool(
        _GROUPS_OF_THREE.match(whole) or _INDIAN_GROUPS.match(whole)
    )


def _decimal_by_shape(body: str) -> str | None:
    """The decimal mark this number proves on its own, if it proves one.

    Returns ``""`` when the shape shows there are no decimals at all.
    """
    dots, commas = body.count("."), body.count(",")
    if dots and commas:
        return max(".,", key=body.rfind)
    if not dots and not commas:
        return ""
    mark = "." if dots else ","
    if dots + commas > 1:
        return ""
    before, after = body.split(mark)
    if len(after) == 3 and 1 <= len(re.sub(r"[' ]", "", before)) <= 3 and before != "0":
        return None
    return mark


def decimal_mark(texts: Iterable[str]) -> str | None:
    """Learn whether a document writes decimals with ``.`` or ``,``."""
    votes: Counter[str] = Counter()
    for text in texts:
        stripped = _strip(apart(text)[0])
        if stripped is None:
            continue
        body, _ = stripped
        mark = _decimal_by_shape(body)
        if mark:
            votes[mark] += 1
        elif mark == "" and is_grouped(body):
            if body.count(".") > 1:
                votes[","] += 1
            elif body.count(",") > 1:
                votes["."] += 1
    if not votes or votes["."] == votes[","]:
        return None
    return max(votes, key=lambda mark: votes[mark])


def parse_with_one_mark(text: str) -> Decimal | None:
    """An amount with the same mark in front of its thousands and its cents: "1.234.56".

    That is what OCR makes of a blurred one. There is only one way to take it, but nobody prints it
    like that, so it may be something else altogether.
    """
    body, negative = _strip(text) or ("", False)
    if not _ONE_MARK.fullmatch(body):
        return None
    other = "," if body[-3] == "." else "."
    value = parse_amount(f"{body[:-3]}{other}{body[-2:]}")
    return -value if value is not None and negative else value


def parse_amount(text: str, mark: str | None = None) -> Decimal | None:
    """Parse one printed amount, or return ``None`` if the text is not one.

    ``mark`` is the document's decimal mark and only matters for text such as
    ``1.234``. Without it, three digits after a lone separator are read as
    thousands, because money is rarely printed with three decimals.
    """
    stripped = _strip(text)
    if stripped is None:
        return None
    body, negative = stripped
    shape = _decimal_by_shape(body)
    if shape is None:
        separator = "." if "." in body else ","
        shape = separator if separator == mark else ""
    whole, _, fraction = body.rpartition(shape) if shape else (body, "", "")
    if fraction and not fraction.isdigit():
        return None
    if whole and not is_grouped(whole):
        return None
    if shape and shape in whole:
        return None
    digits = re.sub(r"\D", "", whole) or "0"
    value = Decimal(f"{digits}.{fraction}" if fraction else digits)
    if value >= TOO_LARGE:
        return None
    return -value if negative else value
