"""Bringing every data set's labels into one shape.

A key that is absent was not labelled and is not scored. A key that is ``None``
was labelled as "not on the document", so returning a value for it is a mistake.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from docintel.domain.amounts import parse_amount

Label = dict[str, Any]


def _european(text: str | None) -> str | None:
    value = parse_amount(text, ",") if text else None
    return None if value is None else str(value)


def _thousands(text: str | None) -> str | None:
    value = parse_amount(text) if text else None
    return None if value is None else str(value)


def _as_list(value: Any) -> list[dict]:
    if isinstance(value, dict):
        return [value]
    return [item for item in value or [] if isinstance(item, dict)]


def public_invoice(raw: dict) -> Label:
    """Labels of the public invoice set. Names come with the address attached."""
    flat = {**raw, **raw.get("header", {}), **raw.get("summary", {})}
    label: Label = {"document_type": "invoice"}
    if number := flat.get("invoice_no"):
        label["invoice_number"] = number
    if day := flat.get("invoice_date"):
        label["invoice_date"] = datetime.strptime(day, "%m/%d/%Y").date().isoformat()  # noqa: DTZ007
    for ours, theirs in (("supplier_name", "seller"), ("customer_name", "client")):
        if flat.get(theirs):
            label[ours] = {"name_and_address": flat[theirs]}
    for ours, theirs in (
        ("subtotal", "total_net_worth"),
        ("tax", "total_vat"),
        ("total", "total_gross_worth"),
    ):
        if amount := _european(flat.get(theirs)):
            label[ours] = amount
    if raw.get("items"):
        label["line_items"] = [
            {
                "description": item.get("item_desc"),
                "quantity": _european(item.get("item_qty")),
                "unit_price": _european(item.get("item_net_price")),
                "amount": _european(item.get("item_net_worth")),
            }
            for item in _as_list(raw["items"])
        ]
    return label


def _printed(raw: dict, *names: str) -> str | None:
    """The text on the page that belongs to the first of these names that has one."""
    parts = (raw.get(name) for name in names)
    return next((part["text"] for part in parts if isinstance(part, dict)), None)


def _last_word(text: str | None) -> str | None:
    return text.split()[-1] if text else None


def _last_amount(text: str | None) -> str | None:
    amounts = re.findall(r"\d[\d.,]*", text or "")
    return _thousands(amounts[-1]) if amounts else None


def public_layout(raw: dict) -> Label:
    """Labels of the public set of invoice layouts, which hold the texts as they are printed.

    The sums on its pages are random, and some tables print dollars above totals in euros. So
    neither the currency nor the lines are labelled, and not the tax if there are two of them.
    """
    day = _last_word(_printed(raw, "DATE"))
    label: Label = {
        "document_type": "invoice",
        "invoice_number": _last_word(_printed(raw, "NUMBER")),
        "invoice_date": day and datetime.strptime(day, "%d-%b-%Y").date().isoformat(),  # noqa: DTZ007
        "subtotal": _last_amount(_printed(raw, "SUB_TOTAL")),
        "total": _last_amount(_printed(raw, "TOTAL", "AMOUNT_DUE")),
    }
    if supplier := _printed(raw, "SELLER_NAME"):
        label["supplier_name"] = supplier
    customer = _printed(raw, "BUYER", "BILL_TO")
    if customer or "SEND_TO" not in raw:
        label["customer_name"] = customer and customer.partition(":")[2].strip().split("\n")[0]
    taxes = [name for name in raw if name == "TAX" or name.startswith("GST(")]
    if len(taxes) < 2:
        label["tax"] = _last_amount(_printed(raw, *taxes))
    return label


def _first(value: Any) -> str | None:
    return next((text for text in value if text), None) if isinstance(value, list) else value


def _line(entry: dict) -> dict[str, str] | None:
    amount = _first(entry.get("price"))
    if not amount and re.sub(r"\D", "", _first(entry.get("cnt")) or "") == "1":
        amount = _first(entry.get("unitprice"))
    name, amount = _first(entry.get("nm")), _thousands(amount)
    return {"description": name, "amount": amount} if name and amount else None


def _charged(menu: list[dict], goal: str | None) -> list[dict[str, str]]:
    """The lines of a receipt. The set lists the options of an item, such as the pearls in a
    tea, below the item. They are lines of their own if the printed sum contains their prices."""
    lines, with_options = [], []
    for entry in menu:
        line = _line(entry)
        options = [option for sub in _as_list(entry.get("sub")) if (option := _line(sub))]
        lines += [line] if line else []
        with_options += [line] if line else []
        with_options += [option for option in options if Decimal(option["amount"])]

    def fits(some: list[dict[str, str]]) -> bool:
        return goal is not None and sum(Decimal(one["amount"]) for one in some) == Decimal(goal)

    return with_options if fits(with_options) and not fits(lines) else lines


def public_receipt(raw: dict) -> Label:
    """Labels of the public receipt set. Shop names and dates are blurred, so not labelled."""
    part = raw.get("sub_total") or {}
    total = raw.get("total") or {}
    part = part if isinstance(part, dict) else {}
    total = total if isinstance(total, dict) else {}
    label: Label = {"document_type": "receipt"}
    for ours, value in (
        ("subtotal", part.get("subtotal_price")),
        ("tax", part.get("tax_price")),
        ("total", total.get("total_price")),
    ):
        if amount := _thousands(_first(value)):
            label[ours] = amount
    goal = label.get("subtotal") or label.get("total")
    label["line_items"] = _charged(_as_list(raw.get("menu")), goal)
    return label
