"""Currencies: which there are, what their signs stand for and how their amounts are printed."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal
from itertools import chain

CURRENCY_CODES = frozenset(
    [
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHF",
        "CLP",
        "CNY",
        "COP",
        "CRC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "UYU",
        "UZS",
        "VED",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XCD",
        "XCG",
        "XOF",
        "XPF",
        "YER",
        "ZAR",
        "ZMW",
        "ZWG",
    ]
)
"""By ISO 4217. The Bulgarian lev is still on invoices from before 2026."""

_DOLLARS = (
    "ARS AUD BBD BMD BND BSD BZD CAD CLP COP CUP DOP FJD GYD HKD JMD KYD LRD MXN NAD NIO NZD SBD "
    "SGD SRD TTD TWD USD UYU XCD"
)
_POUNDS = "EGP FKP GBP GIP LBP SDG SHP SSP SYP"
_FRANCS = "BIF CDF CHF DJF GNF KMF RWF XAF XOF XPF"
_CROWNS = "DKK ISK NOK SEK"
_RUPEES = "INR LKR MUR NPR PKR SCR"
_PESOS = "ARS CLP COP CUP DOP MXN PHP UYU"
_RIALS = "IRR OMR QAR SAR YER"
_DINARS = "BHD DZD IQD JOD KWD LYD RSD TND"
_SHILLINGS = "KES SOS TZS UGX"

SIGNS: dict[str, str] = {
    "$": _DOLLARS,
    "£": _POUNDS,
    "¥": "CNY JPY",
    "€": "EUR",
    "₹": "INR",
    "₩": "KRW",
    "₽": "RUB",
    "₺": "TRY",
    "₫": "VND",
    "đ": "VND",
    "฿": "THB",
    "₱": "PHP",
    "₦": "NGN",
    "₴": "UAH",
    "₪": "ILS",
    "₵": "GHS",
    "₸": "KZT",
    "₼": "AZN",
    "₾": "GEL",
    "֏": "AMD",
    "৳": "BDT",
    "₭": "LAK",
    "₮": "MNT",
    "៛": "KHR",
    "₡": "CRC",
    "₲": "PYG",
    "円": "JPY",
    "元": "CNY HKD MOP TWD",
    "圓": "CNY HKD MOP TWD",
    "원": "KRW",
    "US$": "USD",
    "U$S": "USD",
    "A$": "AUD",
    "AU$": "AUD",
    "C$": "CAD NIO",
    "CA$": "CAD",
    "HK$": "HKD",
    "MX$": "MXN",
    "NT$": "TWD",
    "NZ$": "NZD",
    "R$": "BRL",
    "S$": "SGD",
    "SG$": "SGD",
    "RD$": "DOP",
    "J$": "JMD",
    "TT$": "TTD",
    "EC$": "XCD",
    "N$": "NAD",
    "FJ$": "FJD",
    "$U": "UYU",
    "E£": "EGP",
    "GH₵": "GHS",
    "CN¥": "CNY",
    "JP¥": "JPY",
    "kr": _CROWNS,
    "Rs": _RUPEES,
    "Fr": _FRANCS,
    "SFr": "CHF",
    "CFA": "XAF XOF",
    "FCFA": "XAF XOF",
    "Rp": "IDR",
    "RM": "MYR",
    "RMB": "CNY",
    "NIS": "ILS",
    "TL": "TRY",
    "zł": "PLN",
    "zl": "PLN",
    "Kč": "CZK",
    "Kc": "CZK",
    "Ft": "HUF",
    "lei": "MDL RON",
    "leu": "MDL RON",
    "лв": "BGN",
    "lv": "BGN",
    "руб": "BYN RUB",
    "р": "BYN RUB",
    "грн": "UAH",
    "ден": "MKD",
    "дин": "RSD",
    "din": "RSD",
    "KM": "BAM",
    "Tk": "BDT",
    "Dh": "AED MAD",
    "Dhs": "AED MAD",
    "SR": "SAR",
    "QR": "QAR",
    "KD": "KWD",
    "BD": "BHD",
    "JD": "JOD",
    "DT": "TND",
    "DA": "DZD",
    "LE": "EGP",
    "KSh": "KES",
    "TSh": "TZS",
    "USh": "UGX",
    "Sh": _SHILLINGS,
    "Shs": _SHILLINGS,
    "S/": "PEN",
    "S/.": "PEN",
    "B/.": "PAB",
    "Bs": "BOB VED VES",
    "Br": "BYN ETB",
    "Kz": "AOA",
    "MT": "MZN",
    "R": "ZAR",
    "Q": "GTQ",
    "L": "HNL",
    "K": "MMK PGK ZMW",
    "P": "BWP PHP",
}
"""Signs and abbreviations, and every currency that one can stand for."""

WORDS: dict[str, str] = {
    **dict.fromkeys(("euro", "euros", "евро", "ευρώ"), "EUR"),
    **dict.fromkeys(("dollar", "dollars", "dólar", "dólares"), _DOLLARS),
    **dict.fromkeys(("pound", "pounds"), _POUNDS),
    "sterling": "FKP GBP GIP SHP",
    **dict.fromkeys(("franc", "francs", "franken", "franchi"), _FRANCS),
    **dict.fromkeys(("krone", "kroner", "krona", "kronor", "króna", "krónur"), _CROWNS),
    **dict.fromkeys(("koruna", "koruny", "korun"), "CZK"),
    **dict.fromkeys(("rupee", "rupees"), _RUPEES),
    "rupiah": "IDR",
    "ringgit": "MYR",
    "yen": "JPY",
    **dict.fromkeys(("yuan", "renminbi"), "CNY"),
    "won": "KRW",
    "baht": "THB",
    **dict.fromkeys(("dong", "đồng"), "VND"),
    **dict.fromkeys(("peso", "pesos"), _PESOS),
    **dict.fromkeys(("real", "reais"), "BRL"),
    "rand": "ZAR",
    **dict.fromkeys(("zloty", "zlotys", "złoty", "złote", "złotych"), "PLN"),
    **dict.fromkeys(("forint", "forints"), "HUF"),
    **dict.fromkeys(("lev", "leva", "лев", "лева"), "BGN"),
    **dict.fromkeys(("lira", "liras", "lirası"), "TRY"),
    **dict.fromkeys(("ruble", "rubles", "rouble", "roubles"), "BYN RUB"),
    **dict.fromkeys(("рубль", "рубля", "рублей"), "BYN RUB"),
    **dict.fromkeys(("hryvnia", "hryvnias", "гривня", "гривні", "гривень"), "UAH"),
    **dict.fromkeys(("shekel", "shekels"), "ILS"),
    **dict.fromkeys(("dirham", "dirhams"), "AED MAD"),
    **dict.fromkeys(("riyal", "riyals", "rial", "rials"), _RIALS),
    **dict.fromkeys(("dinar", "dinars", "динар", "динара", "dinara"), _DINARS),
    **dict.fromkeys(("shilling", "shillings"), _SHILLINGS),
    "naira": "NGN",
    **dict.fromkeys(("cedi", "cedis"), "GHS"),
    "taka": "BDT",
    **dict.fromkeys(("tenge", "теңге", "тенге"), "KZT"),
    "lari": "GEL",
    **dict.fromkeys(("sol", "soles"), "PEN"),
    **dict.fromkeys(("boliviano", "bolivianos"), "BOB"),
    **dict.fromkeys(("quetzal", "quetzales"), "GTQ"),
    **dict.fromkeys(("lempira", "lempiras"), "HNL"),
    **dict.fromkeys(("colón", "colones"), "CRC"),
    **dict.fromkeys(("guaraní", "guaraníes"), "PYG"),
    "birr": "ETB",
    "kwacha": "MWK ZMW",
}
"""The names of currencies in several languages, and every currency that one can stand for."""


def in_text(names: Iterable[str]) -> str:
    """A pattern for any of these, unless it is part of a word."""
    letter = r"[^\W\d_]"
    longest_first = sorted(names, key=len, reverse=True)
    # "US$" may be printed as "US $".
    spaced = (re.sub(rf"(?<={letter})(\\\$|£|¥|₵)", r"\\s?\1", re.escape(n)) for n in longest_first)
    return rf"(?<!{letter})(?:{'|'.join(spaced)})(?!{letter})"


_ANY_CASE = WORDS | {sign.casefold(): codes for sign, codes in SIGNS.items() if len(sign) > 1}
_CODE = re.compile(in_text(CURRENCY_CODES))
_SIGN = re.compile(in_text(SIGNS))
_NAME = re.compile(in_text(_ANY_CASE))


def meanings(text: str) -> frozenset[str]:
    """The currencies that a printed sign, code or word can stand for."""
    text = unicodedata.normalize("NFKC", text)
    codes = {text.strip(" .:()").upper()} & CURRENCY_CODES or {*_CODE.findall(text)}
    if codes:
        return frozenset(codes)
    signs = [SIGNS["".join(sign.split())] for sign in _SIGN.findall(text)]
    names = [_ANY_CASE["".join(name.split())] for name in _NAME.findall(text.casefold())]
    return frozenset(chain.from_iterable(map(str.split, signs or names)))


_NO_MINOR_UNIT = frozenset(
    [
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "IDR",
        "ISK",
        "JPY",
        "KMF",
        "KRW",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    ]
)
_THREE_DECIMALS = {
    "BHD": ".",
    "IQD": ".",
    "JOD": ".",
    "KWD": ".",
    "LYD": ".",
    "OMR": ".",
    "TND": ",",
}
"""With the decimal mark that is usual there."""


def minor_unit(code: str | None) -> Decimal:
    """The smallest amount money is normally rounded to in this currency."""
    if code in _NO_MINOR_UNIT:
        return Decimal(1)
    return Decimal("0.001") if code in _THREE_DECIMALS else Decimal("0.01")


def mark_in(code: str | None, learned: str | None) -> str | None:
    """How to read three digits after a lone mark, as in 45.000: as decimals or thousands.

    That is a question of the currency first, and then of what was ``learned`` from the
    other amounts.
    """
    if code in _NO_MINOR_UNIT:
        return None
    return learned or _THREE_DECIMALS.get(code or "")
