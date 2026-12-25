import io

import pytest
from evaluation.synthetic import make_spec, write_pdf, write_scan
from evaluation.synthetic import render as render_specs
from reportlab.pdfgen.canvas import Canvas

from docintel.pipeline import pdf
from docintel.pipeline.errors import DocumentError
from docintel.pipeline.layout import PageSource
from docintel.pipeline.pdf import open_pdf, read_text_layer, render


@pytest.fixture
def make_pdf(tmp_path):
    def make(draw, size=(200, 400), rotate=0, encrypt=None):
        target = tmp_path / "made.pdf"
        canvas = Canvas(str(target), pagesize=size, encrypt=encrypt)
        canvas.setFont("Helvetica", 10)
        if rotate:
            canvas.setPageRotation(rotate)
        draw(canvas)
        canvas.showPage()
        canvas.save()
        return target

    return make


def test_reads_words_with_their_position(make_pdf):
    path = make_pdf(lambda c: (c.drawString(20, 380, "Total due"), c.drawString(150, 40, "9.50")))
    with open_pdf(path) as document:
        page = read_text_layer(document, 1)
    assert page.source is PageSource.TEXT
    assert [word.text for word in page.words] == ["Total", "due", "9.50"]
    total, _, amount = page.words
    assert total.x0 == pytest.approx(20 / 200, abs=0.01)
    assert total.y1 == pytest.approx(20 / 400, abs=0.02)
    assert amount.x0 == pytest.approx(150 / 200, abs=0.01)
    assert amount.y0 > 0.85


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_positions_follow_the_page_as_it_is_displayed(make_pdf, rotation):
    # The word sits in the corner that ends up top-left once the page is turned, and is drawn
    # so that it is upright then. A sideways page is stored 400 wide and 200 tall, and
    # displayed 200 by 400.
    corner = {90: (15, 5), 180: (195, 15), 270: (385, 195)}[rotation]

    def upright(canvas):
        canvas.translate(*corner)
        canvas.rotate(rotation)
        canvas.drawString(0, 0, "Hi")

    with open_pdf(make_pdf(upright, rotate=rotation)) as document:
        page = read_text_layer(document, 1)
    word = page.words[0]
    assert word.x0 < 0.2
    assert word.y0 < 0.2
    assert not word.slanted
    assert (page.width, page.height) == (200, 400)


def _texts(path):
    with open_pdf(path) as document:
        return [word.text for word in read_text_layer(document, 1).words]


def _in_sizes(canvas, *parts, x=20, y=200):
    for text, size, rise in parts:
        canvas.setFont("Helvetica", size)
        canvas.drawString(x, y + rise, text)
        x += canvas.stringWidth(text)


def test_a_watermark_and_the_text_it_runs_into_are_two_words(make_pdf):
    assert _texts(make_pdf(lambda c: _in_sizes(c, ("COPY", 40, -10), ("Total", 10, 0)))) == [
        "COPY",
        "Total",
    ]


def test_small_raised_letters_belong_to_their_word(make_pdf):
    path = make_pdf(lambda c: _in_sizes(c, ("12.", 20, 0), ("99", 10, 8)))
    assert _texts(path) == ["12.99"]


def test_text_along_the_edge_of_the_page_is_not_torn_apart(make_pdf):
    def along_the_edge(canvas):
        canvas.drawString(40, 380, "Total due for all of the goods 9.50")
        canvas.translate(20, 100)
        canvas.rotate(90)
        canvas.drawString(0, 0, "www.wild-lilies.example")

    assert _texts(make_pdf(along_the_edge))[-1] == "www.wild-lilies.example"


@pytest.mark.parametrize("rotation", [0, 90])
@pytest.mark.parametrize("angle", [90, 180, 270])
def test_a_page_that_lies_on_its_side_is_read_as_a_picture(make_pdf, angle, rotation):
    """That turns it upright."""

    def turned(canvas):
        canvas.translate(100, 200)
        canvas.rotate(rotation + angle)
        for line in range(5):
            canvas.drawString(-80, 15 * line, "Coffee beans 9.50")

    with open_pdf(make_pdf(turned, rotate=rotation)) as document:
        assert read_text_layer(document, 1) is None


def test_slanted_text_is_told_from_the_lines_of_the_page(make_pdf):
    def stamped(canvas):
        canvas.drawString(20, 380, "Total 9.50")
        texts = ((40, "PAID 13 May"), (90, "Upwards in the margin"), (2, "Quite level"))
        for angle, text in texts:
            canvas.saveState()
            canvas.translate(60, 60 + angle)
            canvas.rotate(angle)
            canvas.drawString(0, 0, text)
            canvas.restoreState()

    with open_pdf(make_pdf(stamped)) as document:
        page = read_text_layer(document, 1)
    slanted = ["PAID", "13", "May", "Upwards", "in", "the", "margin"]
    assert [word.text for word in page.words if word.slanted] == slanted
    assert [row.text for row in page.rows()[-2:]] == ["PAID 13 May", "Upwards in the margin"]


def test_a_scanned_page_has_no_usable_text_layer(tmp_path):
    scan = tmp_path / "scan.pdf"
    write_scan(render_specs([make_spec(1, "classic")], dpi=60), scan, dpi=60)
    with open_pdf(scan) as document:
        assert read_text_layer(document, 1) is None


def test_a_page_number_stamped_on_a_scan_does_not_hide_the_scan(tmp_path):
    from reportlab.lib.utils import ImageReader

    image = render_specs([make_spec(1, "classic")], dpi=60)[0]
    target = tmp_path / "stamped.pdf"
    canvas = Canvas(str(target), pagesize=(595, 842))
    canvas.drawImage(ImageReader(image), 0, 0, 595, 842)
    canvas.drawString(280, 20, "Page 1 of 1")
    canvas.save()
    with open_pdf(target) as document:
        assert read_text_layer(document, 1) is None


LETTER = [f"Line {number} of a letter about nothing in particular" for number in range(1, 9)]
SHOWN, INVISIBLE = 0, 3


def _picture(canvas, alpha=255):
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    paper = Image.new("RGBA", (120, 170), (245, 245, 240, alpha))
    canvas.drawImage(ImageReader(paper), 0, 0, 595, 842, mask="auto")


def _letter(canvas, mode):
    text = canvas.beginText(60, 700)
    text.setTextRenderMode(mode)
    for line in LETTER:
        text.textLine(line)
    canvas.drawText(text)


@pytest.mark.parametrize(
    "draw",
    [
        lambda c: (_picture(c), _letter(c, INVISIBLE)),
        lambda c: (_letter(c, INVISIBLE), _picture(c)),
        lambda c: (_letter(c, SHOWN), _picture(c)),
        lambda c: (_picture(c), _letter(c, INVISIBLE), c.drawString(60, 30, "Received 13 May")),
    ],
    ids=["invisible", "invisible, below", "covered by the picture", "with a visible stamp"],
)
def test_what_a_scanner_recognised_is_not_taken_for_printed_text(make_pdf, draw):
    with open_pdf(make_pdf(draw, size=(595, 842))) as document:
        assert read_text_layer(document, 1) is None


@pytest.mark.parametrize(
    "draw",
    [
        lambda c: (_picture(c), _letter(c, SHOWN)),
        lambda c: (_letter(c, SHOWN), _picture(c, alpha=40)),
    ],
    ids=["on letter paper", "below a watermark"],
)
def test_a_picture_behind_or_shining_through_the_text_does_not_make_a_scan(make_pdf, draw):
    with open_pdf(make_pdf(draw, size=(595, 842))) as document:
        page = read_text_layer(document, 1)
    assert page.source is PageSource.TEXT
    assert len(page.words) == sum(len(line.split()) for line in LETTER)


def _write(canvas, text, *, x=20, y=200, color=0, size=10, mode=SHOWN, alpha=1):
    canvas.saveState()
    canvas.setFillGray(color, alpha) if isinstance(color, int | float) else canvas.setFillColorRGB(
        *color, alpha
    )
    line = canvas.beginText(x, y)
    line.setFont("Helvetica", size)
    line.setTextRenderMode(mode)
    line.textLine(text)
    canvas.drawText(line)
    canvas.restoreState()


def _band(canvas, color, y=190, height=25):
    canvas.saveState()
    canvas.setFillColorRGB(*color)
    canvas.rect(10, y, 180, height, stroke=0, fill=1)
    canvas.restoreState()


NAVY, GREEN, WHITE = (0.05, 0.1, 0.4), (0, 0.5, 0), (1, 1, 1)


@pytest.mark.parametrize(
    "hide",
    [
        lambda c: _write(c, "Pay 1.00", color=1),
        lambda c: _write(c, "Pay 1.00", color=0.96),
        lambda c: _write(c, "Pay 1.00", mode=INVISIBLE),
        lambda c: _write(c, "Pay 1.00", alpha=0),
        lambda c: _write(c, "Pay 1.00", size=0.5),
        lambda c: _write(c, "Pay 1.00", x=300),
        lambda c: (_band(c, NAVY), _write(c, "Pay 1.00", color=NAVY)),
        lambda c: (_write(c, "Pay 1.00"), _band(c, WHITE)),
        lambda c: _write(c, "Pay 1.00", y=370, color=1),
        lambda c: _write(c, "Pay 1.00", x=22, y=377, color=1),
    ],
    ids=[
        "white on white",
        "nearly white on white",
        "in invisible letters",
        "transparent",
        "too small to be read",
        "beside the page",
        "in the colour of its band",
        "covered",
        "white, right below the total",
        "white, over the total",
    ],
)
def test_text_that_nobody_can_see_is_not_read(make_pdf, hide):
    def draw(canvas):
        _write(canvas, "Total due on 13 May 9.50", y=380)
        hide(canvas)

    assert _texts(make_pdf(draw)) == ["Total", "due", "on", "13", "May", "9.50"]


@pytest.mark.parametrize(
    "draw",
    [
        lambda c: (_band(c, NAVY), _write(c, "Pay 9.50", color=1)),
        lambda c: _write(c, "Pay 9.50", color=0.78, size=7),
        lambda c: (_band(c, GREEN), _write(c, "Pay 9.50", color=(0.985, 0, 0))),
        lambda c: _write(c, "Pay 9.50", size=4),
        lambda c: (_write(c, "Pay 9.50"), _write(c, "COPY", size=60, color=0.9)),
        lambda c: (c.beginForm("f"), _write(c, "Pay 9.50"), c.endForm(), c.doForm("f")),
    ],
    ids=[
        "white on a dark band",
        "small and light grey",
        "red on a green just as dark",
        "small print",
        "below a watermark",
        "in a form that is drawn as a whole",
    ],
)
def test_text_that_is_hard_to_see_is_read_all_the_same(make_pdf, draw):
    texts = _texts(make_pdf(lambda c: (_write(c, "Total due on 13 May", y=380), draw(c))))
    assert texts[:7] == ["Total", "due", "on", "13", "May", "Pay", "9.50"]


def test_an_amount_that_was_written_over_another_replaces_it(make_pdf):
    def draw(canvas):
        _write(canvas, "Total due 1,250.00")
        canvas.setFillGray(1)
        canvas.rect(64, 196, 60, 14, stroke=0, fill=1)
        _write(canvas, "9,850.00", x=66)

    assert _texts(make_pdf(draw)) == ["Total", "due", "9,850.00"]


def test_an_unseen_digit_beside_a_number_does_not_change_it(make_pdf):
    def draw(canvas):
        _write(canvas, "Total due 250.00", x=20)
        _write(canvas, "9", x=66 - 5.56, color=1)
        _write(canvas, "Balance 1", x=20, y=150)
        _write(canvas, "75.00", x=20 + canvas.stringWidth("Balance 1", "Helvetica", 10), y=150)

    assert _texts(make_pdf(draw)) == ["Total", "due", "250.00", "Balance", "175.00"]


def test_a_page_with_nothing_but_unseen_text_is_empty(make_pdf):
    with open_pdf(make_pdf(lambda c: _letter(c, INVISIBLE), size=(595, 842))) as document:
        page = read_text_layer(document, 1)
    assert (page.source, page.words) == (PageSource.TEXT, [])


def test_letters_that_are_drawn_as_shapes_are_read_as_a_picture(make_pdf):
    """Programs for layout can turn all text into outlines."""

    def an_h(canvas):
        canvas.lines([(20, 200, 20, 220), (32, 200, 32, 220), (20, 210, 32, 210)])

    with open_pdf(make_pdf(an_h)) as document:
        assert read_text_layer(document, 1) is None
    with open_pdf(make_pdf(lambda c: None)) as document:
        assert read_text_layer(document, 1).words == []


def test_what_was_typed_into_a_form_is_read(make_pdf):
    def draw(canvas):
        _write(canvas, "Total due", y=300)
        canvas.acroForm.textfield(value="9,850.00", x=70, y=295, width=100, height=16, fontSize=10)

    assert _texts(make_pdf(draw)) == ["Total", "due", "9,850.00"]


def test_a_page_covered_with_text_upon_text_is_read_as_a_picture(make_pdf):
    path = make_pdf(lambda c: [_write(c, f"Total {n}") for n in range(40)])
    with open_pdf(path) as document:
        assert read_text_layer(document, 1) is None


def test_renders_a_page_at_the_requested_resolution(make_pdf):
    path = make_pdf(lambda c: c.drawString(20, 380, "x"))
    with open_pdf(path) as document:
        assert render(document, 1, dpi=144).shape == (800, 400, 3)
        assert max(render(document, 1, dpi=300, max_side=500).shape) == 500


def test_a_damaged_file_says_so(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.7\n" + b"garbage" * 50)
    with pytest.raises(DocumentError) as caught, open_pdf(broken):
        pass
    assert caught.value.code == "corrupt_file"


def test_a_truncated_file_never_crashes_the_reader(tmp_path):
    buffer = io.BytesIO()
    write_pdf([make_spec(1, "classic"), make_spec(2, "strip")], buffer)
    cut = tmp_path / "cut.pdf"
    cut.write_bytes(buffer.getvalue()[: len(buffer.getvalue()) // 2])
    # PDFium may rebuild part of a cut file; what it can't open is reported as damaged.
    try:
        with open_pdf(cut) as document:
            outcome = "opened" if len(document) >= 0 else "impossible"
    except DocumentError as error:
        outcome = error.code
    assert outcome in ("opened", "corrupt_file")


def test_a_password_protected_file_says_so(make_pdf):
    path = make_pdf(lambda c: c.drawString(20, 380, "secret"), encrypt="hunter2")
    with pytest.raises(DocumentError) as caught, open_pdf(path):
        pass
    assert caught.value.code == "password_protected"


def test_a_page_with_more_text_than_fits_on_paper_is_refused(make_pdf, monkeypatch):
    path = make_pdf(lambda c: [c.drawString(20, 380 - 10 * row, "ten marks!") for row in range(20)])
    with open_pdf(path) as document:
        monkeypatch.setattr(pdf, "MAX_CHARACTERS", 250)
        assert read_text_layer(document, 1).text.count("marks!") == 20
        monkeypatch.setattr(pdf, "MAX_CHARACTERS", 150)
        with pytest.raises(DocumentError) as caught:
            read_text_layer(document, 1)
    assert caught.value.code == "too_much_text"


def test_text_that_a_database_refuses_never_leaves_the_reader(tmp_path):
    """Fonts can map a glyph to half a surrogate pair or to a control character."""
    cmap = (
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap "
        b"/CMapName /X def /CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange "
        b"3 beginbfchar <41> <D800> <42> <0001> <43> <0043> endbfchar endcmap end end"
    )
    content = b"BT /F1 12 Tf 20 50 Td (CCCCCCCCCCCCCCACBC) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 100] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >> stream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>",
        b"<< /Length %d >> stream\n%s\nendstream" % (len(cmap), cmap),
    ]
    body = b"%PDF-1.7\n"
    for number, content in enumerate(objects, 1):
        body += b"%d 0 obj %s endobj\n" % (number, content)
    (tmp_path / "odd.pdf").write_bytes(body + b"trailer << /Root 1 0 R /Size 7 >>\n%%EOF")
    with open_pdf(tmp_path / "odd.pdf") as document:
        page = read_text_layer(document, 1)
    text = "".join(word.text for word in page.words)
    assert text.count("C") == 16
    assert all(letter == "\ufffd" or letter.isprintable() for letter in text)
    text.encode("utf-8")
