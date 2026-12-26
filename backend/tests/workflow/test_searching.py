from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text, update

from docintel.db.models import Chunk, Document, Record, RecordLine
from docintel.db.types import ChunkKind, ReviewStatus
from docintel.domain.invoice import DocumentType
from docintel.pipeline.files import FileKind
from docintel.services import reviews
from docintel.services.embedding import LocalEmbedder
from docintel.services.indexing import record_chunks
from docintel.services.search import Filters, Piece, search
from tests.support.bench import WordHashes, new_bench
from tests.support.files import text_pdf, workbook
from tests.support.papers import Goods, Paper
from tests.support.services import empty, new_settings

pytestmark = pytest.mark.services


def printed(supplier, number, day, item, amount, currency="EUR", customer="Globex Corporation"):
    return text_pdf(
        [
            "INVOICE",
            supplier,
            f"Invoice number: {number}",
            f"Invoice date: {day}",
            "Bill to:",
            customer,
            "",
            f"{item}   {amount}",
            f"Total: {amount} {currency}",
        ],
        papers=[
            Paper(
                number=number,
                supplier=supplier,
                customer=customer,
                day=day,
                currency=currency,
                items=(Goods(item, amount),),
                total=amount,
            )
        ],
    )


def fill(bench):
    bench.process(
        "chairs.pdf",
        printed("Oakline Ltd", "OAK-77", "2026-03-10", "Ergonomic desk chair", "480.00"),
    )
    bench.process(
        "bolts.pdf",
        printed("Stahl Krüger KG", "RE-2026-0815", "2026-05-02", "Edelstahlschrauben M8", "95.20"),
    )
    bench.process(
        "coffee.pdf",
        printed("Bean Bros", "BB 1001", "2026-05-20", "Coffee beans 1 kg", "61.00", "USD"),
    )
    bench.process(
        "notice.pdf", text_pdf(["Dear partner,", "our warehouse in Porto moves to Lisbon in June."])
    )


@pytest.fixture(scope="class")
def archive(database_url, database, tmp_path_factory):
    bench = new_bench(new_settings(database_url, tmp_path_factory.mktemp("archive")), database)
    fill(bench)
    yield bench
    empty(database)
    bench.close()


@pytest.fixture(scope="class")
def understood(database_url, database, tmp_path_factory):
    """The same archive, indexed with the real model."""
    settings = new_settings(database_url, tmp_path_factory.mktemp("archive"))
    bench = new_bench(settings, database)
    bench.runtime.embedder = LocalEmbedder(settings.embedding_model, settings.model_dir)
    fill(bench)
    goods = {
        "Window cleaning": "40.00",
        "Monitor 27 inch": "180.00",
        "Safety helmet": "25.00",
        "Oat milk": "3.00",
        "Parking permit": "12.00",
    }
    lines = [f"{item}   {amount}" for item, amount in goods.items()]
    heading = ["INVOICE", "Allgood Ltd", "Invoice number: AG-5", "Invoice date: 2026-04-02", ""]
    supplies = Paper(
        number="AG-5",
        supplier="Allgood Ltd",
        day="2026-04-02",
        currency="EUR",
        items=tuple(Goods(item, amount) for item, amount in goods.items()),
        total="260.00",
    )
    content = text_pdf([*heading, *lines, "Total: 260.00 EUR"], papers=[supplies])
    bench.process("supplies.pdf", content)
    yield bench
    empty(database)
    bench.close()


def find(bench, query="", **filters):
    page = search(bench.runtime, query, Filters(**filters))
    return [hit.filename for hit in page.hits]


def quoted(bench, query):
    """What is quoted from the best result, and which words of it are marked."""
    [hit, *_] = search(bench.runtime, query, Filters()).hits
    text = "".join(piece.text for piece in hit.snippet)
    return text, [piece.text for piece in hit.snippet if piece.match]


@pytest.mark.shared_data
class TestArchive:
    @pytest.mark.parametrize("query", ["OAK-77", "oak 77", "oak77", "invoice OAK-77"])
    def test_an_invoice_number_is_found_however_it_is_written(self, archive, query):
        assert find(archive, query)[0] == "chairs.pdf"

    @pytest.mark.parametrize("query", ["95.20", "95,20", "95.20 EUR", "€95.20"])
    def test_an_amount_is_found_however_it_is_written(self, archive, query):
        assert find(archive, query)[0] == "bolts.pdf"

    @pytest.mark.parametrize("query", ["Krüger", "KRÜGER", "kruger"])
    def test_case_and_accents_do_not_matter(self, archive, query):
        assert find(archive, query)[0] == "bolts.pdf"

    def test_words_are_found_in_plain_pages(self, archive):
        assert find(archive, "warehouse Lisbon")[0] == "notice.pdf"

    @pytest.mark.parametrize(
        ("query", "expected"),
        [("oakl", "chairs.pdf"), ("RE-2026-08", "bolts.pdf"), ("re202608", "bolts.pdf")],
    )
    def test_the_beginning_of_a_word_or_number_is_enough(self, archive, query, expected):
        assert find(archive, query)[0] == expected

    def test_a_question_may_have_words_that_are_not_in_the_document(self, archive):
        assert find(archive, "all the invoices from Oakline") == ["chairs.pdf"]
        assert find(archive, "blue chairs, Oakline, Ergonomic") == ["chairs.pdf"]

    @pytest.mark.parametrize("query", ["OAK-78", "RE-2026-0816", "BB-77", "2026/1001"])
    def test_a_number_that_does_not_exist_finds_nothing(self, archive, query):
        assert find(archive, query) == []

    def test_a_quoted_phrase_must_occur_as_it_is(self, archive):
        assert find(archive, '"moves to Lisbon"') == ["notice.pdf"]
        assert find(archive, '"Lisbon moves"') == []

    def test_each_document_or_record_appears_once(self, archive):
        names = find(archive, "invoice total EUR")
        assert len(names) == len(set(names))

    def test_filters_narrow_the_result(self, archive):
        assert find(archive, currency="USD") == ["coffee.pdf"]
        assert find(archive, supplier="KRÜGER") == ["bolts.pdf"]
        assert find(archive, supplier="%") == []
        assert find(archive, document_type=DocumentType.CREDIT_NOTE) == []
        assert find(archive, date_from=date(2026, 5, 1), date_to=date(2026, 5, 10)) == ["bolts.pdf"]
        assert find(archive, total_min=Decimal(90), total_max=Decimal(100)) == ["bolts.pdf"]
        assert find(archive, "invoice", currency="USD") == ["coffee.pdf"]

    def test_without_words_the_newest_come_first(self, archive):
        assert find(archive) == ["coffee.pdf", "bolts.pdf", "chairs.pdf"]

    def test_a_review_status_can_be_asked_for(self, archive):
        everything = set(find(archive))
        waiting = set(find(archive, status=ReviewStatus.NEEDS_REVIEW))
        passed = set(find(archive, status=ReviewStatus.PASSED))
        assert waiting | passed == everything
        assert not waiting & passed

    def test_a_hit_says_where_and_why(self, archive):
        [hit, *_] = search(archive.runtime, "warehouse", Filters()).hits
        assert hit.record_id is None
        assert hit.page == 1
        assert Piece("warehouse", match=True) in hit.snippet
        [hit, *_] = search(archive.runtime, "OAK-77", Filters()).hits
        assert hit.record_id
        assert hit.invoice_number == "OAK-77"
        assert (hit.total, hit.currency) == (Decimal("480.00"), "EUR")

    @pytest.mark.parametrize(
        ("query", "marked"),
        [
            ("moves to Lisbon", ["moves", "Lisbon"]),
            ('"moves to Lisbon"', ["moves", "to", "Lisbon"]),
            ("BB 1001", ["BB", "1001"]),
        ],
    )
    def test_words_that_say_nothing_are_not_marked(self, archive, query, marked):
        assert quoted(archive, query)[1] == marked

    def test_what_was_bought_is_quoted_without_what_is_shown_anyway(self, archive):
        assert quoted(archive, "desk chair") == ("Ergonomic desk chair", ["desk", "chair"])

    def test_a_match_in_the_rest_of_an_invoice_is_quoted_too(self, archive):
        text, marked = quoted(archive, "Oakline")
        assert "Oakline Ltd" in text
        assert marked == ["Oakline"]

    @pytest.mark.parametrize("query", ["%", "&|!", "':*", "\\", "  ", "()", '"', "a" * 5000])
    def test_odd_input_is_only_text(self, archive, query):
        find(archive, query)


def test_thousands_may_be_separated(bench):
    bench.process(
        "rack.pdf", printed("NetSource Inc", "N-1", "2026-06-11", "Server rack", "1449.00")
    )
    for query in ("1,449.00", "1.449,00", "1449"):
        assert find(bench, query) == ["rack.pdf"]


def test_a_snippet_shows_the_part_that_matches(bench):
    filler = "Nothing of interest happened here on that day. " * 6
    bench.process("diary.pdf", text_pdf([filler, "The Krüger forklift broke down.", filler]))
    [hit] = search(bench.runtime, "kruger forklift", Filters()).hits
    assert [piece.text for piece in hit.snippet if piece.match] == ["Krüger", "forklift"]
    assert len("".join(piece.text for piece in hit.snippet)) <= 200


BILL = Paper(number="A-1", supplier="Acme Ltd", day="2026-03-01", currency="EUR", total="9")


def test_a_page_with_an_invoice_leads_to_the_invoice(bench):
    pdf = text_pdf(
        [
            "INVOICE",
            "Acme Ltd",
            "Invoice number: A-1",
            "Invoice date: 2026-03-01",
            "Total: 10.00 EUR",
        ],
        ["Our new office is in Hamburg."],
        papers=[replace(BILL, total="10.00")],
    )
    document_id = bench.process("mixed.pdf", pdf)
    [hit] = search(bench.runtime, "Hamburg", Filters()).hits
    assert (hit.page, hit.record_id) == (2, bench.records(document_id)[0].id)
    assert (hit.kind, hit.sheet, hit.row) == (FileKind.PDF, None, None)
    assert find(bench, "Hamburg", currency="EUR") == ["mixed.pdf"]
    assert find(bench, "Hamburg", currency="USD") == []


LETTERS = (
    ["INVOICE", "Acme Ltd", "Invoice number: A-1", "Invoice date: 2026-03-01", "Total: 9 EUR"],
    ["Our new office is in Hamburg."],
    ["The old one was in Bremen."],
)
"""An invoice of three pages for the system. A person may see another one in it."""


def best(bench, query):
    """The page of the best result, and its invoice."""
    [hit, *_] = search(bench.runtime, query, Filters()).hits
    return hit.page, hit.record_id


def test_an_invoice_inside_of_a_longer_one_takes_only_its_own_pages(bench):
    document_id = bench.process("mixed.pdf", text_pdf(*LETTERS, papers=[BILL]))
    [first] = bench.records(document_id)
    second = reviews.add_by_hand(bench.runtime, document_id, first_page=2)
    assert best(bench, "Hamburg") == (2, second)
    assert best(bench, "Bremen") == (3, first.id)
    assert find(bench, "Hamburg", currency="EUR") == []
    assert find(bench, "Bremen", currency="EUR") == ["mixed.pdf"]


def test_a_longer_invoice_does_not_take_the_pages_of_one_inside_of_it(bench):
    document_id = bench.process("letters.pdf", text_pdf(["Dear partner,"], *LETTERS[1:]))
    inside = reviews.add_by_hand(bench.runtime, document_id, first_page=2)
    around = reviews.add_by_hand(bench.runtime, document_id, first_page=1, last_page=3)
    assert best(bench, "Hamburg") == (2, inside)
    assert best(bench, "Bremen") == (3, around)


def test_a_page_with_two_invoices_belongs_to_the_one_that_was_read(bench):
    page = [*LETTERS[0], *LETTERS[1]]
    document_id = bench.process("receipts.pdf", text_pdf(page, papers=[BILL]))
    [first] = bench.records(document_id)
    beside = reviews.add_by_hand(bench.runtime, document_id, first_page=1)
    assert best(bench, "Hamburg") == (1, first.id)
    reviews.correct(bench.runtime, beside, 1, {"supplier_name": "Zimmerei Quast"})
    [hit, *_] = search(bench.runtime, "Quast", Filters()).hits
    assert hit.record_id == beside


def test_a_corrected_invoice_is_still_found_by_the_text_of_its_pages(bench):
    document_id = bench.process("mixed.pdf", text_pdf(*LETTERS, papers=[BILL]))
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"total": "10.00"})
    assert best(bench, "Hamburg") == (2, record.id)


def test_rows_of_a_ledger_are_found_too(bench):
    rows = [["Invoice No", "Date", "Supplier", "Total"]]
    rows += [[f"L-{n}", "2026-03-01", f"Supplier {n}", 10 + n] for n in range(1, 40)]
    bench.process("ledger.xlsx", workbook({"Ledger": rows}))
    [hit, *_] = search(bench.runtime, "L-17", Filters()).hits
    assert (hit.invoice_number, hit.total) == ("L-17", Decimal(27))
    assert (hit.kind, hit.sheet, hit.row) == (FileKind.SPREADSHEET, "Ledger", 18)
    [listed, *_] = search(bench.runtime, "", Filters()).hits
    assert (listed.kind, listed.sheet, listed.row) == (FileKind.SPREADSHEET, "Ledger", 2)


def test_a_sheet_without_an_invoice_is_found_by_its_name(bench):
    notes = [["Delivery times"], ["Our forklift is being repaired until Friday."]]
    bench.process("notes.xlsx", workbook({"Prices": [["Nothing yet"]], "Remarks": notes}))
    [hit] = search(bench.runtime, "forklift", Filters()).hits
    assert (hit.record_id, hit.sheet, hit.row) == (None, "Remarks", None)


def test_a_page_has_a_meaning_of_its_own_only_if_no_goods_are_known(bench):
    bench.process(
        "chairs.pdf", printed("Oakline Ltd", "OAK-77", "2026-03-10", "Desk chair", "480.00")
    )
    bench.process("notice.pdf", text_pdf(["Dear partner,", "our warehouse moves to Lisbon."]))
    pages = (
        select(Document.filename, Chunk.meaning_id.is_not(None))
        .join(Chunk, Chunk.document_id == Document.id)
        .where(Chunk.kind == ChunkKind.PAGE)
    )
    with bench.runtime.database.session() as session:
        assert dict(session.execute(pages).all()) == {"chairs.pdf": False, "notice.pdf": True}


class Synonyms(WordHashes):
    """Knows that a tacker is a stapler."""

    def embed(self, texts):
        return super().embed([text.replace("tacker", "stapler") for text in texts])


def store(bench, filename, *goods_of_each):
    """A file of invoices that has been processed, given with what was bought on each."""
    with bench.runtime.database.session() as session, session.begin():
        same = {"kind": "pdf", "media_type": "x", "size_bytes": 1, "sha256": filename}
        document = Document(filename=filename, storage_key=filename, **same)
        session.add(document)
        session.flush()
        records = [
            Record(
                document_id=document.id,
                position=page,
                first_page=page,
                last_page=page,
                document_type=DocumentType.INVOICE,
                fields={},
                currency="USD" if page % 2 else "EUR",
                lines=[RecordLine(position=n, description=one) for n, one in enumerate(goods)],
            )
            for page, goods in enumerate(goods_of_each, 1)
        ]
        session.add_all(records)
        session.flush()
        session.add_all(record_chunks(session, bench.runtime.embedder, records))


def test_a_rare_thing_is_found_among_thousands_of_common_ones(bench):
    bench.runtime.embedder = Synonyms()
    common = ["Shipping", "Consulting hours", "Office paper", "Coffee beans"]
    store(bench, "common.pdf", *[common] * 600)
    store(bench, "rare.pdf", ["Left-handed stapler"])
    with bench.runtime.database.session() as session, session.begin():
        session.execute(text("ANALYZE"))
    assert find(bench, "tacker") == ["rare.pdf"]


def test_all_invoices_with_the_same_thing_are_found_newest_first(bench):
    bench.runtime.embedder = Synonyms()
    store(bench, "may.pdf", ["Stapler"], ["Stapler", "Ink"], ["Ink"])
    store(bench, "june.pdf", ["Stapler"])
    found = search(bench.runtime, "tacker", Filters()).hits
    assert [(hit.filename, hit.page) for hit in found] == [
        ("june.pdf", 1),
        ("may.pdf", 2),
        ("may.pdf", 1),
    ]
    [hit] = search(bench.runtime, "tacker", Filters(currency="EUR")).hits
    assert (hit.filename, hit.page) == ("may.pdf", 2)


class Interrupted(WordHashes):
    """Something else happens whenever a text is being understood."""

    def __init__(self, happening):
        self.happening = happening

    def embed(self, texts):
        self.happening()
        return super().embed(texts)


def test_an_invoice_is_found_that_was_decided_on_while_it_was_added(bench):
    def approve():
        [record] = bench.records(document_id)
        reviews.decide(bench.runtime, record.id, record.version, "approved")

    bench.runtime.embedder = Interrupted(approve)
    document_id = bench.upload(
        "march.pdf", printed("Oakline Ltd", "OAK-77", "2026-03-10", "Stapler", "48.00")
    )
    bench.run()

    assert bench.records(document_id)[0].review_status == ReviewStatus.APPROVED
    bench.runtime.embedder = Synonyms()
    assert find(bench, "tacker") == ["march.pdf"]


def test_a_page_knows_its_invoice_that_was_added_while_the_page_was(bench):
    added = []

    def add():
        if not added:
            added.append(reviews.add_by_hand(bench.runtime, document_id, first_page=2))

    bench.runtime.embedder = Interrupted(add)
    document_id = bench.upload("letters.pdf", text_pdf(["Dear partner,"], *LETTERS[1:]))
    bench.run()

    assert best(bench, "Hamburg") == (2, *added)


class Vague(WordHashes):
    """Finds everything similar to everything else."""

    def embed(self, texts):
        return super().embed(["the same"] * len(texts))


def numbers(bench, query):
    return [hit.invoice_number for hit in search(bench.runtime, query, Filters()).hits]


@pytest.fixture
def similar(bench):
    """An archive in which each of the goods is as close to a question as can be."""
    bench.runtime.embedder = Vague()
    rows = [
        ["Invoice No", "Date", "Supplier", "Customer", "Total"],
        ["A-1", "2026-03-01", "Thomas Group Inc", "Rush LLC", 10],
        ["A-2", "2026-03-02", "Davila Group Inc", "Jackson-Thomas Inc", 20],
        ["A-3", "2026-03-03", "Stahl Krüger KG", "Rush LLC", 30],
        ["A-4", "2026-03-04", "Thomas Group LLC", "Rush LLC", 40],
        ["A-5", "2026-03-05", "Carter Cars Ltd", "Rush LLC", 50],
        ["A-6", "2026-03-06", "Carter Cartons Ltd", "Rush LLC", 60],
    ]
    bench.process("ledger.xlsx", workbook({"Ledger": rows}))
    for number, supplier, item in (
        ("B-1", "Thomas Group Inc", "Ladder"),
        ("B-2", "Oakline Ltd", "Paint"),
        ("B-3", "Bean Bros", "Glue"),
    ):
        text = printed(supplier, number, "2026-04-01", item, "48.00", customer="Rush LLC")
        bench.process(f"{number}.pdf", text)
    return bench


@pytest.mark.parametrize("query", ["Thomas Group Inc", "THOMAS GROUP, INC.", "thomas group inc?"])
def test_the_invoices_of_a_company_come_first_when_its_name_is_typed(similar, query):
    first, second, third, fourth, *others = numbers(similar, query)
    assert [first, second] == ["B-1", "A-1"]  # the newest first
    assert third == "A-4"  # another legal form
    assert fourth == "A-2"  # all of its words, in two names
    assert set(others) == {"B-2", "B-3"}


@pytest.mark.parametrize(
    "query", ["Thomas Group", "invoices from Thomas Group", "all the Thomas Group invoices"]
)
def test_a_company_can_be_typed_without_its_legal_form(similar, query):
    assert numbers(similar, query)[:4] == ["B-1", "A-1", "A-4", "A-2"]


@pytest.mark.parametrize("query", ["Krüger", "invoices from kruger", "stahl krüger march"])
def test_words_that_were_typed_count_more_than_a_similar_meaning(similar, query):
    assert numbers(similar, query)[0] == "A-3"


def test_words_that_only_begin_alike_do_not_bury_what_was_meant(similar):
    assert set(numbers(similar, "car")[:2]) & {"B-1", "B-2", "B-3"}


def test_many_articles_do_not_put_an_older_invoice_first(bench):
    store(bench, "older.pdf", ["Gloves", "Hammers", "Ladders"])
    store(bench, "newer.pdf", ["Paint"])
    with bench.runtime.database.session() as session, session.begin():
        session.execute(update(Record).values(total=Decimal("250.00")))

    assert find(bench, "250.00") == ["newer.pdf", "older.pdf"]


def test_results_come_in_pages(bench):
    rows = [["Invoice No", "Date", "Supplier", "Total"]]
    rows += [[f"L-{n}", "2026-03-01", "Acme Ltd", 10 + n] for n in range(1, 40)]
    bench.process("ledger.xlsx", workbook({"Ledger": rows}))
    first = search(bench.runtime, "", Filters(), limit=25)
    second = search(bench.runtime, "", Filters(), limit=25, offset=25)
    assert (len(first.hits), first.more) == (25, True)
    assert (len(second.hits), second.more) == (14, False)
    assert not {hit.record_id for hit in first.hits} & {hit.record_id for hit in second.hits}


@pytest.mark.shared_data
class TestByMeaning:
    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            ("office furniture", "chairs.pdf"),
            ("screws", "bolts.pdf"),
            ("Kaffee", "coffee.pdf"),
            ("relocation of the storage hall", "notice.pdf"),
        ],
    )
    def test_things_are_found_in_other_words_and_languages(self, understood, query, expected):
        assert find(understood, query)[0] == expected

    def test_one_thing_among_many_is_found_and_marked(self, understood):
        assert find(understood, "head protection") == ["supplies.pdf"]
        text, marked = quoted(understood, "head protection")
        assert text.startswith("Window cleaning; Monitor 27 inch; Safety helmet")
        assert marked == ["Safety helmet"]

    def test_what_is_much_further_off_than_the_best_is_left_out(self, understood):
        assert find(understood, "oat milk") == ["supplies.pdf"]  # which is close to coffee
        assert find(understood, "Kaffee") == ["coffee.pdf"]

    def test_an_unrelated_question_finds_nothing(self, understood):
        assert find(understood, "quarterly rainfall in Norway") == []
