"""The form of what the AI model answers. The prompts explain every part of it by its name.

All parts are required, and what isn't there is null: some providers accept no other form, and
a model that has to say null doesn't forget to look.

Some parts are only there for the model itself, because it fills in the form from top to bottom.
Having to say first what the page calls a value, which dates are other ones, or whose bank account
is given keeps it from taking the next best thing for what isn't printed.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from docintel.domain.dates import Order
from docintel.domain.invoice import DocumentType, Lookalike

DateOrder = Literal["day_first", "month_first"]
ORDERS: dict[DateOrder | None, Order] = {"day_first": "dmy", "month_first": "mdy"}


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Printed(Answer):
    label: str | None
    text: str
    line: int
    doubt: str | None


class PrintedDate(Printed):
    country: str | None
    iso: str | None


class OtherDate(Answer):
    label: str | None
    text: str


class PrintedCurrency(Printed):
    code: str


class PrintedTax(Printed):
    rate: str | None
    included: bool


class PrintedItem(Answer):
    line: int
    description: str | None
    quantity: str | None
    unit_price: str | None
    discount: str | None
    discount_rate: str | None
    tax_rates: list[str]
    taxes: list[str]
    amount: str | None
    doubt: str | None


class PageStart(Answer):
    page: int
    number: str | None
    starts: bool


class PagesAnswer(Answer):
    pages: list[PageStart]


class ListColumn(Answer):
    column: str
    holds: Literal[
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "currency",
        "subtotal",
        "discount",
        "discount_rate",
        "charges",
        "tax",
        "tax_rate",
        "total",
        "item_description",
        "item_quantity",
        "item_unit_price",
        "item_discount",
        "item_discount_rate",
        "item_tax",
        "item_tax_rate",
        "item_net_amount",
        "item_gross_amount",
    ]
    doubt: str | None


class ListCurrency(Answer):
    cell: str
    text: str
    code: str


class ListAnswer(Answer):
    first_row: int
    one_row_is: Literal["invoice", "line_item"]
    columns: list[ListColumn]
    date_order: DateOrder | None
    currencies: list[ListCurrency]


class SheetAnswer(Answer):
    kind: Literal["list", "document", "other"]
    lists: list[ListAnswer]
    other_rows: list[int]


class InvoiceAnswer(Answer):
    document_type: Literal[
        DocumentType.INVOICE,
        DocumentType.CREDIT_NOTE,
        DocumentType.RECEIPT,
        Lookalike.PRO_FORMA,
        Lookalike.QUOTATION,
        Lookalike.ORDER,
        Lookalike.ORDER_CONFIRMATION,
        Lookalike.DELIVERY_NOTE,
        Lookalike.STATEMENT,
        Lookalike.REMINDER,
        Lookalike.CORRECTION,
        Lookalike.DRAFT,
        Lookalike.CANCELLED,
        Lookalike.OTHER,
    ]
    other_documents: list[str]
    invoice_number: Printed | None
    other_dates: list[OtherDate]
    invoice_date: PrintedDate | None
    supplier_details: str | None
    supplier_name: Printed | None
    customer_name: Printed | None
    currency: PrintedCurrency | None
    line_items: list[PrintedItem]
    subtotal: Printed | None
    discount: Printed | None
    charges: list[Printed]
    taxes: list[PrintedTax]
    total: Printed | None
