import csv
import io
from decimal import Decimal
from uuid import uuid4

import pytest
from evaluation.synthetic import make_spec

from docintel.domain.invoice import LINE_COLUMNS
from tests.support.files import invoice_pdf, ledger, specs_pdf, text_pdf, workbook

pytestmark = pytest.mark.services


@pytest.fixture
def record(api, reviewer):
    document_id = api.bench.process("march.pdf", invoice_pdf(3))
    [found] = reviewer.get(f"/v1/documents/{document_id}/records").json()["items"]
    return found


def change(client, record, changes, version=None):
    match = {"If-Match": f'"{version or record["version"]}"'}
    return client.patch(f"/v1/records/{record['id']}", json=changes, headers=match)


def test_a_record_shows_values_with_their_source(reviewer, record):
    spec = make_spec(3, "classic")
    answer = reviewer.get(f"/v1/records/{record['id']}")
    full = answer.json()
    assert answer.headers["etag"] == f'"{record["version"]}"'
    total = full["fields"]["total"]
    assert (Decimal(total["value"]), total["status"]) == (spec.total, "found")
    assert total["evidence"]["page"] == 1
    assert len(total["evidence"]["box"]) == 4
    assert len(full["line_items"]) == len(spec.items)
    assert full["line_items"][0]["description"] == spec.items[0].description
    assert full["document"]["filename"] == "march.pdf"
    assert full["issues"] == []


def test_a_correction_answers_with_the_new_state(reviewer, record):
    answer = change(reviewer, record, {"total": "1.00", "supplier_name": "Acme Ltd"})
    assert answer.status_code == 200
    full = answer.json()
    assert full["fields"]["total"] | {"evidence": None} == {
        "value": "1.00",
        "status": "corrected",
        "confidence": 1.0,
        "evidence": None,
        "note": None,
    }
    assert answer.headers["etag"] == f'"{full["version"]}"'
    assert full["version"] > record["version"]
    assert full["review_status"] == "needs_review"
    assert "total_mismatch" in {issue["code"] for issue in full["issues"]}


def test_two_people_cannot_overwrite_each_other(reviewer, record):
    assert change(reviewer, record, {"total": "1.00"}).status_code == 200
    late = change(reviewer, record, {"total": "2.00"})
    assert (late.status_code, late.json()["code"]) == (412, "changed_meanwhile")
    path = f"/v1/records/{record['id']}"
    assert reviewer.patch(path, json={"total": "2.00"}).status_code == 428
    assert reviewer.patch(path, json={}, headers={"If-Match": "soon"}).status_code == 428


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"total": "a lot"}, "total"),
        ({"invoice_date": "31.12.2026"}, "invoice_date"),
        ({"currency": "Gold"}, "currency"),
        ({"line_items": [{"amount": "many"}]}, "line_items.0.amount"),
        ({"line_items": [{"amount": "1.00", "was": 99}]}, "line_items.0.was"),
        ({"line_items": [{"amount": "1.00", "was": -1}]}, "line_items.0.was"),
        ({"colour": "red"}, "colour"),
        ({"total": {"value": 1}}, "total"),
    ],
)
def test_a_wrong_value_is_explained_at_its_field(reviewer, record, changes, field):
    answer = change(reviewer, record, changes)
    assert answer.status_code == 422
    [error] = answer.json()["errors"]
    assert error["field"] == field
    assert error["message"]


def test_a_change_without_any_value_changes_nothing(reviewer, record):
    approved = reviewer.post(
        f"/v1/records/{record['id']}/decision",
        json={"decision": "approved"},
        headers={"If-Match": f'"{record["version"]}"'},
    ).json()
    after = change(reviewer, record, {}, version=approved["version"])
    assert (after.status_code, after.json()) == (200, approved)
    assert change(reviewer, record, {}).status_code == 412


def test_text_that_cannot_be_stored_is_refused(reviewer, record):
    odd = "Acme\x00Ltd"
    answers = [
        change(reviewer, record, {"supplier_name": odd}),
        change(reviewer, record, {"line_items": [{"description": odd}]}),
        reviewer.get("/v1/documents", params={"filename": odd}),
        reviewer.get("/v1/search", params={"total_min": "1E+999999"}),
    ]
    assert [answer.status_code for answer in answers] == [422] * 4
    assert {answer.json()["code"] for answer in answers} == {"invalid_request"}


def test_line_items_can_be_replaced(reviewer, record):
    paper = {
        "description": "Paper",
        "quantity": "2",
        "unit_price": "1.125",
        "discount_rate": "10",
        "discount": None,
        "tax_rate": "20",
        "tax": "0.41",
        "amount": "2.03",
    }
    ink = {"description": "Ink", "quantity": "1", "discount": "0.50", "amount": "4.50"}
    first, second = change(reviewer, record, {"line_items": [paper, ink]}).json()["line_items"]
    assert {name: first[name] for name in paper} == paper
    assert first["evidence"] is None
    assert {name: value for name, value in second.items() if value and name != "status"} == ink


def test_a_line_says_which_of_its_values_a_person_entered(reviewer, record):
    before = reviewer.get(f"/v1/records/{record['id']}").json()["line_items"]
    assert [line["status"] for line in before] == [{} for _ in before]
    lines = [
        {name: line[name] for name in LINE_COLUMNS} | {"was": n} for n, line in enumerate(before)
    ]
    lines[0]["description"] = "Desk"
    after = change(reviewer, record, {"line_items": lines}).json()["line_items"]
    assert after[0] == before[0] | {"description": "Desk", "status": {"description": "corrected"}}
    assert after[1:] == before[1:]


def test_decisions_and_who_made_them(reviewer, record):
    path = f"/v1/records/{record['id']}"
    full = change(reviewer, record, {"total": "1.00"}).json()
    for decision, status in (("approved", "approved"), ("open", "needs_review")):
        answer = reviewer.post(
            f"{path}/decision",
            json={"decision": decision},
            headers={"If-Match": f'"{full["version"]}"'},
        )
        full = answer.json()
        assert full["review_status"] == status
    history = reviewer.get(f"{path}/history").json()
    assert [entry["action"] for entry in history] == ["open", "approved", "corrected"]
    assert {entry["user"] for entry in history} == {"Reviewer"}
    [step] = history[-1]["changes"]
    assert (step["field"], step["new"]) == ("total", "1.00")
    assert Decimal(step["old"]) == make_spec(3, "classic").total


def test_the_other_copy_of_a_duplicate_is_named(api, reviewer):
    api.bench.process("march.pdf", invoice_pdf(3))
    second = api.bench.process("copy.pdf", specs_pdf([make_spec(3, "classic")] * 1) + b"\n%copy")
    [record] = reviewer.get(f"/v1/documents/{second}/records").json()["items"]
    full = reviewer.get(f"/v1/records/{record['id']}").json()
    [issue] = [issue for issue in full["issues"] if issue["code"] == "duplicate_invoice"]
    assert issue["related"]["filename"] == "march.pdf"
    assert (issue["related"]["page"], issue["related"]["row"]) == (1, None)


def test_reviewing_goes_from_one_open_invoice_to_the_next(api, reviewer):
    rows = [["Invoice No", "Date", "Supplier", "Total"]]
    rows += [["A-1", "2026-03-01", "Acme Ltd", None], ["A-2", "2026-03-01", "Acme Ltd", 5]]
    rows += [["A-3", "2026-03-01", "Acme Ltd", None]]
    first = api.bench.process("a.xlsx", workbook({"A": rows}))
    second = api.bench.process("b.xlsx", workbook({"B": [rows[0], ["B-1", None, None, None]]}))
    [a1, a2, a3] = api.bench.records(first)
    [b1] = api.bench.records(second)
    following = lambda **params: reviewer.get("/v1/review/next", params=params).json()  # noqa: E731
    assert following() == {"record_id": str(a1.id), "document_id": str(first), "waiting": 3}
    assert following(after=str(a1.id))["record_id"] == str(a3.id)
    assert following(after=str(a3.id))["record_id"] == str(b1.id)
    assert following(after=str(b1.id))["record_id"] == str(a1.id)
    assert a2.review_status == "passed"


def test_the_invoices_on_one_page(api, reviewer):
    specs = [make_spec(seed, "classic") for seed in (3, 4)]
    document_id = api.bench.process("both.pdf", specs_pdf(specs))
    path = f"/v1/documents/{document_id}/records"
    first, second = reviewer.get(path).json()["items"]

    def on(first_page, last_page):
        chosen = {"page_from": first_page, "page_to": last_page}
        return reviewer.get(path, params=chosen).json()["items"]

    for record in (first, second):
        for number in range(record["first_page"], record["last_page"] + 1):
            assert on(number, number) == [record]
    end = second["last_page"]
    assert on(1, end) == [first, second]
    assert on(end + 1, end + 9) == []
    assert reviewer.get(path, params={"page_from": 0}).status_code == 422


def test_an_invoice_in_a_workbook_says_where_it_is(api, reviewer):
    head = ["Invoice No", "Date", "Supplier", "Total"]
    rows = [head, ["A-1", "2026-03-01", "Acme Ltd", 10], ["A-1", "2026-03-01", "Acme Ltd", 10]]
    document_id = api.bench.process("book.xlsx", workbook({"March": rows}))
    first, second = reviewer.get(f"/v1/documents/{document_id}/records").json()["items"]
    assert (first["sheet"], first["row"]) == ("March", 2)
    full = reviewer.get(f"/v1/records/{second['id']}").json()
    assert (full["sheet"], full["row"]) == ("March", 3)
    [issue] = [issue for issue in full["issues"] if issue["code"] == "duplicate_invoice"]
    assert (issue["related"]["sheet"], issue["related"]["row"]) == ("March", 2)
    assert "book.xlsx, sheet March, row 2" in issue["message"]


def test_nothing_left_to_review(reviewer):
    answer = reviewer.get("/v1/review/next").json()
    assert answer == {"record_id": None, "document_id": None, "waiting": 0}


def test_records_can_be_searched_and_filtered(api, reviewer):
    api.bench.process("march.pdf", invoice_pdf(3))
    api.bench.process("letter.pdf", text_pdf(["Dear partner,", "our warehouse moves to Lisbon."]))
    spec = make_spec(3, "classic")
    [hit] = reviewer.get("/v1/search", params={"q": spec.number}).json()["hits"]
    assert (hit["filename"], hit["invoice_number"]) == ("march.pdf", spec.number)
    assert Decimal(hit["total"]) == spec.total
    [page] = reviewer.get("/v1/search", params={"q": "warehouse"}).json()["hits"]
    assert (page["filename"], page["record_id"]) == ("letter.pdf", None)
    assert {"text": "warehouse", "match": True} in page["snippet"]
    narrowed = {"q": "", "total_min": str(spec.total), "currency": spec.currency}
    assert len(reviewer.get("/v1/search", params=narrowed).json()["hits"]) == 1
    for wrong in ({"limit": 1000}, {"date_from": "soon"}, {"status": "odd"}, {"unknown": 1}):
        assert reviewer.get("/v1/search", params=wrong).status_code == 422


def test_records_can_be_exported(api, reviewer, tmp_path):
    api.bench.process("march.pdf", invoice_pdf(3))
    api.bench.process("ledger.xlsx", ledger(tmp_path, 4, 5))
    answer = reviewer.get("/v1/records/export.csv")
    assert answer.headers["content-type"] == "text/csv; charset=utf-8"
    assert answer.headers["content-disposition"].startswith("attachment")
    rows = list(csv.DictReader(io.StringIO(answer.content.decode("utf-8-sig"), newline="")))
    assert [row["File"] for row in rows] == ["ledger.xlsx", "ledger.xlsx", "march.pdf"]
    assert rows[2]["Invoice number"] == make_spec(3, "classic").number
    assert [(row["Page"], row["Row"]) for row in rows] == [("", "4"), ("", "5"), ("1", "")]
    only = reviewer.get("/v1/records/export.csv", params={"document_type": "invoice"})
    assert len(only.content.decode("utf-8-sig").strip().splitlines()) == 2


class TestComparisons:
    @pytest.fixture
    def report(self, api, reviewer, tmp_path):
        left = api.bench.process("invoices.pdf", invoice_pdf(1, 2))
        right = api.bench.process("ledger.xlsx", ledger(tmp_path, 1, 3))
        body = {"name": "March", "left": [str(left)], "right": [str(right)]}
        answer = reviewer.post("/v1/comparisons", json=body)
        assert answer.status_code == 201
        return answer.json()

    def test_a_comparison_can_be_made_and_read(self, reviewer, report):
        assert report["summary"] | {"left_total": {}, "right_total": {}} == {
            "matched": 1,
            "mismatched": 0,
            "left_only": 1,
            "right_only": 1,
            "left_total": {},
            "right_total": {},
        }
        path = f"/v1/comparisons/{report['id']}"
        assert reviewer.get(path).json()["name"] == "March"
        pairs = reviewer.get(f"{path}/pairs", params={"status": "left_only"}).json()
        assert [pair["left"]["invoice_number"] for pair in pairs["pairs"]] == [
            make_spec(2, "classic").number
        ]
        assert pairs["more"] is False

    def test_the_list_is_short_whatever_was_compared(self, reviewer, report):
        body = {side: [one["id"] for one in report[side]] for side in ("left", "right")}
        second = reviewer.post("/v1/comparisons", json=body | {"name": "Again"}).json()
        first_page = reviewer.get("/v1/comparisons", params={"limit": 1}).json()
        assert [set(one) for one in first_page["items"]] == [
            {"id", "name", "summary", "created_at"}
        ]
        assert (first_page["items"][0]["id"], first_page["more"]) == (second["id"], True)
        last_page = reviewer.get("/v1/comparisons", params={"limit": 1, "offset": 1}).json()
        assert ([one["id"] for one in last_page["items"]], last_page["more"]) == (
            [report["id"]],
            False,
        )

    def test_a_side_takes_thousands_of_files(self, reviewer):
        most = reviewer.get("/v1/options").json()["max_files_per_comparison"]
        assert most == 5000
        files = [str(uuid4()) for _ in range(most + 1)]
        answer = reviewer.post("/v1/comparisons", json={"left": files[1:], "right": files[1:]})
        assert answer.json()["code"] == "same_document"
        answer = reviewer.post("/v1/comparisons", json={"left": files, "right": files[:1]})
        assert (answer.status_code, answer.json()["errors"]) == (
            422,
            [{"field": "left", "message": "Compare at most 5,000 files at once, not 5,001."}],
        )

    def test_a_comparison_says_when_it_is_out_of_date(self, reviewer, report):
        path = f"/v1/comparisons/{report['id']}"
        assert reviewer.get(path).json()["outdated"] is False
        records = reviewer.get(f"/v1/documents/{report['left'][0]['id']}/records").json()["items"]
        assert change(reviewer, records[0], {"total": "1.00"}).status_code == 200
        assert reviewer.get(path).json()["outdated"] is True

    def test_one_pair_leads_to_the_next(self, reviewer, report):
        path = f"/v1/comparisons/{report['id']}/pairs"
        second = reviewer.get(f"{path}/2").json()
        assert (second["pair"]["status"], second["number"]) == ("left_only", 2)
        assert (second["previous"], second["next"]) == (1, 3)
        alone = reviewer.get(f"{path}/2", params={"status": "left_only"}).json()
        assert (alone["number"], alone["previous"], alone["next"]) == (1, None, None)
        missing = reviewer.get(f"{path}/9")
        assert (missing.status_code, missing.json()["code"]) == (404, "pair_not_found")

    def test_a_comparison_can_be_exported_and_deleted(self, reviewer, report):
        path = f"/v1/comparisons/{report['id']}"
        export = reviewer.get(f"{path}/export.csv")
        assert export.headers["content-type"] == "text/csv; charset=utf-8"
        assert export.content.decode("utf-8-sig").splitlines()[1].startswith("Equal")
        assert reviewer.delete(path).status_code == 204
        assert reviewer.get(path).status_code == 404

    def test_a_side_without_invoices_is_explained(self, api, reviewer):
        letter = api.bench.process("letter.pdf", text_pdf(["Dear partner,", "thank you."]))
        invoice = api.bench.process("invoice.pdf", invoice_pdf(1))
        body = {"name": "x", "left": [str(invoice)], "right": [str(letter)]}
        answer = reviewer.post("/v1/comparisons", json=body)
        assert (answer.status_code, answer.json()["errors"][0]["field"]) == (422, "right")
