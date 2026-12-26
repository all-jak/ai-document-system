import io

import numpy as np
import pytest
from PIL import Image

from docintel.db.types import Role
from docintel.services import documents
from tests.support.files import invoice_pdf, ledger, text_pdf, with_damaged_page, workbook

pytestmark = pytest.mark.services


def upload(client, *files, **params):
    parts = [("files", (name, content)) for name, content in files]
    return client.post("/v1/documents", files=parts, params=params)


def test_every_uploaded_file_gets_its_own_answer(api, reviewer):
    pdf = invoice_pdf(1)
    first = upload(reviewer, ("march.pdf", pdf))
    assert first.status_code == 202
    [march] = first.json()["results"]
    assert (march["filename"], march["status"]) == ("march.pdf", "accepted")

    answer = upload(
        reviewer, ("again.pdf", pdf), ("notes.docx", b"PK\x03\x04 no"), ("empty.pdf", b"")
    )
    again, notes, empty = answer.json()["results"]
    assert (again["status"], again["document_id"]) == ("duplicate", march["document_id"])
    assert (notes["status"], notes["document_id"]) == ("rejected", None)
    assert notes["error"]["message"]
    assert empty["error"]["code"] == "empty_file"

    [forced] = upload(reviewer, ("again.pdf", pdf), force=True).json()["results"]
    assert forced["status"] == "accepted"


def test_too_large_and_too_many(make_api):
    client = make_api(max_upload_mb=1, max_files_per_upload=2, max_request_mb=3).signed_in()
    [large] = upload(client, ("big.pdf", b"%PDF-1.7" + bytes(1_200_000))).json()["results"]
    assert large["error"]["code"] == "too_large"
    many = upload(client, *[(f"{n}.pdf", b"%PDF-1.7") for n in range(3)])
    assert (many.status_code, many.json()["code"]) == (422, "invalid_upload")
    flood = upload(client, ("huge.pdf", b"%PDF-1.7" + bytes(4_000_000)))
    assert (flood.status_code, flood.json()["code"]) == (413, "request_too_large")


class Body:
    """An upload that tells how much of it was taken, and not beforehand how long it is."""

    headers = {"Content-Type": "multipart/form-data; boundary=x"}  # noqa: RUF012

    def __init__(self, parts: int) -> None:
        self.parts = parts
        self.taken = 0

    def __iter__(self):
        yield b'--x\r\nContent-Disposition: form-data; name="files"; filename="a.pdf"\r\n\r\n'
        for _ in range(self.parts):
            self.taken += 1
            yield b"%PDF" + bytes(250_000)


def test_an_upload_that_does_not_say_how_long_it_is_ends_at_the_limit(make_api):
    client = make_api(max_request_mb=1).signed_in()
    body = Body(parts=5)
    answer = client.post("/v1/documents", content=iter(body), headers=body.headers)
    assert (answer.status_code, answer.json()["code"]) == (413, "request_too_large")


def test_a_stranger_can_make_the_server_read_nothing(api):
    body = Body(parts=100)
    answer = api.client().post("/v1/documents", content=iter(body), headers=body.headers)
    assert answer.status_code == 401
    assert body.taken == 0
    large = api.client().post("/v1/auth/login", json={"email": "a", "password": "x" * 3_000_000})
    assert (large.status_code, large.json()["code"]) == (413, "request_too_large")


def test_a_file_that_can_not_be_stored_does_not_stop_the_others(api, reviewer, monkeypatch):
    accept = documents.accept

    def sometimes(runtime, name, *args, **options):
        if name == "b.pdf":
            raise OSError("no space left on device")
        return accept(runtime, name, *args, **options)

    monkeypatch.setattr(documents, "accept", sometimes)
    files = [(f"{name}.pdf", invoice_pdf(seed)) for seed, name in enumerate("abc", 1)]
    results = upload(reviewer, *files).json()["results"]
    assert [one["status"] for one in results] == ["accepted", "rejected", "accepted"]
    assert results[1]["error"]["code"] == "internal_error"
    assert "space" not in results[1]["error"]["message"]


def test_a_document_can_be_followed_until_it_is_done(api, reviewer):
    [accepted] = upload(reviewer, ("march.pdf", invoice_pdf(1, 2))).json()["results"]
    path = f"/v1/documents/{accepted['document_id']}"
    waiting = reviewer.get(path).json()
    assert (waiting["status"], waiting["page_count"]) == ("queued", None)
    api.bench.run()
    done = reviewer.get(path).json()
    assert done["status"] in ("completed", "needs_review")
    assert (done["page_count"], done["pages_done"], done["records"]) == (2, 2, 2)
    assert done["uploaded_by"] == "Reviewer"
    records = reviewer.get(f"{path}/records").json()
    assert [record["first_page"] for record in records["items"]] == [1, 2]
    assert records["more"] is False
    second = reviewer.get(f"{path}/records", params={"offset": 1}).json()["items"]
    assert [record["first_page"] for record in second] == [2]
    rejected = reviewer.get(f"{path}/records", params={"status": "rejected"}).json()
    assert rejected["items"] == []
    steps = [event["stage"] for event in reviewer.get(f"{path}/events").json()]
    assert steps[0] == "upload"
    assert "finish" in steps


def test_the_list_is_newest_first_and_comes_in_parts(api, reviewer):
    ids = [str(api.bench.process(f"{n}.pdf", invoice_pdf(n))) for n in range(1, 6)]
    first = reviewer.get("/v1/documents", params={"limit": 3}).json()
    assert [item["id"] for item in first["items"]] == ids[:1:-1]
    rest = reviewer.get("/v1/documents", params={"limit": 3, "before": first["next"]}).json()
    assert [item["id"] for item in rest["items"]] == ids[1::-1]
    assert rest["next"] is None
    one = first["items"][0]
    assert (one["records"], one["filename"]) == (1, "5.pdf")
    assert one["first_record"]["invoice_number"]


def test_the_list_can_be_narrowed(api, reviewer):
    api.bench.process("march.pdf", invoice_pdf(1))
    api.bench.process("letter.pdf", text_pdf(["Dear partner,", "thank you."]))
    api.bench.upload("april.pdf", invoice_pdf(2))
    names = lambda **params: [  # noqa: E731
        item["filename"] for item in reviewer.get("/v1/documents", params=params).json()["items"]
    ]
    assert names(status="queued") == ["april.pdf"]
    assert names(status=["queued", "needs_review"]) == ["april.pdf", "letter.pdf"]
    assert names(filename="MAR") == ["march.pdf"]
    assert names(filename="%") == []
    assert reviewer.get("/v1/documents", params={"status": "odd"}).status_code == 422


def test_a_page_can_be_seen(api, reviewer):
    document_id = api.bench.process("march.pdf", invoice_pdf(1))
    path = f"/v1/documents/{document_id}/pages/1"
    page = reviewer.get(path).json()
    assert (page["number"], page["source"]) == (1, "text")
    text, x0, y0, x1, y1 = page["words"][0]
    assert text
    assert 0 <= x0 < x1 <= 1
    assert 0 <= y0 < y1 <= 1
    image = reviewer.get(f"{path}/image", params={"width": 800})
    assert image.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(image.content)).width == pytest.approx(800, abs=2)
    assert "private" in image.headers["cache-control"]
    unchanged = reviewer.get(
        f"{path}/image", params={"width": 800}, headers={"If-None-Match": image.headers["etag"]}
    )
    assert (unchanged.status_code, unchanged.content) == (304, b"")
    assert reviewer.get(f"/v1/documents/{document_id}/pages/9").status_code == 404
    assert reviewer.get(f"/v1/documents/{document_id}/pages/9/image").status_code == 404


def test_a_page_says_when_it_was_hard_to_read(api, reviewer):
    from docintel.db.models import DocumentPage

    document_id = api.bench.process("march.pdf", invoice_pdf(1, 2, 3))
    with api.bench.runtime.database.session() as session, session.begin():
        for number, certainty in ((1, 0.95), (2, 0.99)):
            session.get_one(DocumentPage, (document_id, number)).ocr_confidence = certainty
    path = f"/v1/documents/{document_id}/pages"
    assert [page["hard_to_read"] for page in reviewer.get(path).json()] == [True, False, False]
    assert reviewer.get(f"{path}/1").json()["hard_to_read"] is True


def test_a_page_is_shown_the_way_it_was_read(api, reviewer, monkeypatch):
    """A scan that lies on its side is turned upright, as the boxes refer to that."""
    from sqlalchemy import update

    from docintel.db.models import DocumentPage

    document_id = api.bench.process("march.pdf", invoice_pdf(1))
    path = f"/v1/documents/{document_id}/pages/1/image"
    upright = Image.open(io.BytesIO(reviewer.get(path, params={"width": 600}).content))
    with api.bench.runtime.database.session() as session, session.begin():
        session.execute(update(DocumentPage).values(turn=90))
    turned = Image.open(io.BytesIO(reviewer.get(path, params={"width": 600}).content))
    assert upright.size[0] < upright.size[1]
    assert turned.size[0] > turned.size[1]


def test_a_damaged_page_has_no_image_but_a_reason(api, reviewer):
    pdf = with_damaged_page(invoice_pdf(1, 2), 2)
    document_id = api.bench.process("march.pdf", pdf)
    pages = reviewer.get(f"/v1/documents/{document_id}/pages").json()
    good, damaged = pages
    assert good["error_message"] is None
    assert "damaged" in damaged["error_message"]
    image = reviewer.get(f"/v1/documents/{document_id}/pages/2/image")
    assert (image.status_code, image.json()["code"]) == (404, "corrupt_page")
    [issue] = reviewer.get(f"/v1/documents/{document_id}").json()["issues"]
    dismissed = reviewer.post(f"/v1/documents/{document_id}/issues/{issue['id']}/dismiss")
    assert dismissed.status_code == 204
    assert reviewer.get(f"/v1/documents/{document_id}").json()["issues"][0]["dismissed"] is True


def test_a_sheet_is_shown_as_cells(api, reviewer):
    rows = [["Invoice No", "Date", "Supplier", "Total"], ["A-1", "2026-03-01", "Acme Ltd", 10.5]]
    document_id = api.bench.process("ledger.xlsx", workbook({"March": rows}))
    page = reviewer.get(f"/v1/documents/{document_id}/pages/1").json()
    assert (page["source"], page["label"], page["words"]) == ("sheet", "March", [])
    assert ["D2", "10.50"] in page["cells"]
    image = reviewer.get(f"/v1/documents/{document_id}/pages/1/image")
    assert (image.status_code, image.json()["code"]) == (404, "no_image")


def test_the_original_file_can_be_downloaded_but_not_run(api, reviewer):
    pdf = invoice_pdf(1)
    document_id = api.bench.process("Rechnung März.pdf", pdf)
    answer = reviewer.get(f"/v1/documents/{document_id}/file")
    assert answer.content == pdf
    disposition = answer.headers["content-disposition"]
    assert disposition.startswith("attachment")
    assert "filename*=UTF-8''Rechnung%20M%C3%A4rz.pdf" in disposition
    assert answer.headers["x-content-type-options"] == "nosniff"


def test_pages_of_a_sheet_say_which_rows_they_hold(api, reviewer, tmp_path):
    lines = ["Invoice No,Supplier,Total", *(f"INV-{n},Acme Ltd,{n}.50" for n in range(1, 251))]
    document_id = api.bench.process("long.csv", "\n".join(lines).encode())
    path = f"/v1/documents/{document_id}/pages"
    pages = reviewer.get(path).json()
    assert [(page["first_row"], page["last_row"]) for page in pages] == [(1, 200), (201, 251)]
    second = reviewer.get(f"{path}/2").json()
    assert (second["first_row"], second["cells"][0]) == (201, ["A201", "INV-200"])
    printed = api.bench.process("march.pdf", invoice_pdf(1))
    [page] = reviewer.get(f"/v1/documents/{printed}/pages").json()
    assert (page["first_row"], page["last_row"]) == (None, None)


def test_all_copies_in_a_file_can_be_set_aside_at_once(api, reviewer):
    ours = api.bench.process("ours.pdf", invoice_pdf(1, 2))
    path = f"/v1/documents/{api.bench.process('theirs.pdf', invoice_pdf(1, 2, 3))}"
    copies = {"document_id": str(ours), "filename": "ours.pdf"}
    before = reviewer.get(path).json()
    assert (before["waiting"], before["copies"]) == (2, copies | {"waiting": 2, "set_aside": 0})

    done = reviewer.post(f"{path}/copies", json={"decision": "rejected"}).json()
    assert (done["status"], done["waiting"]) == ("completed", 0)
    assert done["copies"] == copies | {"waiting": 0, "set_aside": 2}
    back = reviewer.post(f"{path}/copies", json={"decision": "open"}).json()
    assert back["copies"] == before["copies"]
    assert reviewer.post(f"{path}/copies", json={"decision": "approved"}).status_code == 422


def test_processing_can_be_repeated(api, reviewer):
    document_id = api.bench.upload("march.pdf", invoice_pdf(1))
    path = f"/v1/documents/{document_id}/reprocess"
    busy = reviewer.post(path, json={"scope": "all"})
    assert (busy.status_code, busy.json()["code"]) == (409, "still_processing")
    api.bench.run()
    assert reviewer.post(path, json={"scope": "all"}).status_code == 202
    assert reviewer.get(f"/v1/documents/{document_id}").json()["status"] == "queued"
    assert reviewer.post(path, json={"scope": "some"}).status_code == 422


def test_an_invoice_can_be_typed_in(api, reviewer):
    document_id = api.bench.process("letter.pdf", text_pdf(["Dear partner,", "thank you."]))
    created = reviewer.post(f"/v1/documents/{document_id}/records", json={"first_page": 1})
    assert created.status_code == 201
    record = created.json()
    assert record["fields"]["total"]["status"] == "missing"
    [step] = reviewer.get(f"/v1/records/{record['id']}/history").json()
    assert (step["action"], step["user"], step["changes"]) == ("added", "Reviewer", [])
    beside = reviewer.post(f"/v1/documents/{document_id}/records", json={"first_page": 1})
    assert beside.status_code == 201
    listed = reviewer.get(f"/v1/documents/{document_id}/records").json()["items"]
    assert [one["id"] for one in listed] == [record["id"], beside.json()["id"]]
    missing = reviewer.post(f"/v1/documents/{document_id}/records", json={"first_page": 7})
    assert missing.status_code == 422
    assert missing.json()["errors"] == [
        {"field": "first_page", "message": "The document does not have these pages."}
    ]


def test_an_admin_can_delete(api):
    admin = api.signed_in(Role.ADMIN)
    document_id = api.bench.process("march.pdf", invoice_pdf(1))
    assert admin.delete(f"/v1/documents/{document_id}").status_code == 204
    assert admin.get(f"/v1/documents/{document_id}").status_code == 404


def test_failed_jobs_are_listed_and_can_be_tried_again(api, reviewer):
    document_id = api.bench.process("broken.pdf", b"%PDF-1.7\nthis is no pdf at all, only its name")
    [job] = reviewer.get("/v1/jobs", params={"status": "failed"}).json()["items"]
    assert (job["filename"], job["document_id"]) == ("broken.pdf", str(document_id))
    assert job["error_message"]
    assert reviewer.post(f"/v1/jobs/{job['id']}/retry").status_code == 202
    assert reviewer.get("/v1/jobs", params={"status": "failed"}).json()["items"] == []
    [job] = reviewer.get("/v1/jobs", params={"status": "queued"}).json()["items"]
    assert job["kind"] == "inspect"


def test_all_failed_jobs_can_be_tried_again_at_once(api, reviewer):
    api.bench.process("broken.pdf", b"%PDF-1.7\nthis is no pdf at all, only its name")
    answer = reviewer.post("/v1/jobs/retry")
    assert (answer.status_code, answer.json()) == (202, {"documents": 1, "left": 0})
    assert reviewer.get("/v1/jobs", params={"status": "failed"}).json()["items"] == []
    assert api.signed_in(Role.VIEWER).post("/v1/jobs/retry").status_code == 403


def test_waiting_jobs_come_in_the_order_in_which_they_are_done(make_api):
    api = make_api(pages_per_job=5)
    reviewer = api.signed_in()
    api.bench.upload("long.pdf", text_pdf(*[[f"Page {n}"] for n in range(1, 13)]))
    api.bench.step()  # opened, so its pages are planned
    api.bench.upload("short.pdf", invoice_pdf(1))

    def waiting(**params):
        params |= {"status": "queued", "limit": 2}
        answer = reviewer.get("/v1/jobs", params=params).json()
        return [(job["filename"], job["first_page"]) for job in answer["items"]], answer["next"]

    first, cursor = waiting()
    assert first == [("short.pdf", None), ("long.pdf", 1)]
    second, cursor = waiting(cursor=cursor)
    assert (second, cursor) == ([("long.pdf", 6), ("long.pdf", 11)], None)


def test_finished_jobs_come_newest_first(api, reviewer):
    api.bench.process("march.pdf", invoice_pdf(1))
    first = reviewer.get("/v1/jobs", params={"limit": 2}).json()
    rest = reviewer.get("/v1/jobs", params={"cursor": first["next"]}).json()
    kinds = [job["kind"] for job in first["items"] + rest["items"]]
    assert kinds == ["index", "index", "finish", "extract", "read", "inspect"]
    assert rest["next"] is None


def test_a_job_names_the_pages_it_is_about(api, reviewer, tmp_path):
    api.bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    api.bench.process("ledger.xlsx", ledger(tmp_path, 4, 5))
    jobs = reviewer.get("/v1/jobs", params={"status": "done"}).json()["items"]

    def pages(filename, kind):
        return [
            (job["document_kind"], job["first_page"], job["last_page"])
            for job in jobs
            if (job["filename"], job["kind"]) == (filename, kind)
        ]

    assert pages("batch.pdf", "inspect") == [("pdf", None, None)]
    assert pages("batch.pdf", "read") == [("pdf", 1, 3)]
    assert pages("batch.pdf", "extract") == [("pdf", 1, 3)]
    assert pages("ledger.xlsx", "read") == [("spreadsheet", None, None)]


def test_a_photo_is_shown_at_most_in_its_own_size(api, reviewer):
    picture = io.BytesIO()
    Image.fromarray(np.full((300, 200, 3), 255, np.uint8)).save(picture, "PNG")
    document_id = api.bench.upload("small.png", picture.getvalue())
    with api.bench.runtime.database.session() as session, session.begin():
        from docintel.db.models import DocumentPage

        session.add(DocumentPage(document_id=document_id, number=1, source="ocr"))
    image = reviewer.get(f"/v1/documents/{document_id}/pages/1/image", params={"width": 1000})
    assert Image.open(io.BytesIO(image.content)).size == (200, 300)
