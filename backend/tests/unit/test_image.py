import io

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest
from evaluation.synthetic import degrade, make_spec, render
from PIL import Image

from docintel.pipeline.errors import DocumentError
from docintel.pipeline.image import (
    assess,
    count_frames,
    is_full_of_print,
    load_frame,
    prepare,
    straighten,
)
from tests.support.files import text_pdf


@pytest.fixture(scope="module")
def clean():
    return render([make_spec(3, "classic", lines=6)], dpi=120)[0]


def as_array(image):
    return np.asarray(image)[:, :, ::-1].copy()


def test_a_clean_page_has_no_warnings(clean):
    assert assess(as_array(clean)).warnings == ()


def test_blur_and_poor_contrast_are_reported(clean):
    from PIL import ImageFilter

    blurred = clean.filter(ImageFilter.GaussianBlur(4))
    assert "blurry" in assess(as_array(blurred)).warnings
    grey = Image.eval(clean, lambda value: 150 + value // 8)
    assert "low_contrast" in assess(as_array(grey)).warnings


FEW_WORDS = ["Total: 1,250.00 EUR", "Please pay within 30 days.", "Acme Ltd, London"]


def sheet(*lines):
    with pdfium.PdfDocument(text_pdf(list(lines))) as document:
        return document[0].render(scale=200 / 72).to_pil().convert("RGB")


@pytest.mark.parametrize("lines", [1, 3])
@pytest.mark.parametrize("scanned", [False, True])
def test_a_page_with_a_few_words_is_not_blank(lines, scanned):
    page = sheet(*FEW_WORDS[:lines])
    quality = assess(as_array(degrade(page, seed=lines) if scanned else page))
    assert quality.warnings == ()
    assert quality.contrast > 0.35


def test_an_empty_sheet_is_blank_whatever_the_scanner_adds():
    assert assess(as_array(sheet())).warnings == ("blank",)
    assert assess(as_array(degrade(sheet(), seed=1))).warnings == ("blank",)


@pytest.mark.parametrize("sigma", [0, 5, 12])
def test_a_page_is_full_of_print_even_when_nobody_can_read_it(clean, sigma):
    page = as_array(clean)
    assert is_full_of_print(cv2.GaussianBlur(page, (0, 0), sigma) if sigma else page)


def back_of_a_page(height=1700, width=1200):
    """Empty, but for two punched holes, the shadow of the scanner, a staple and a fold."""
    page = np.full((height, width, 3), 250, np.uint8)
    for y in (height // 2 - 236, height // 2 + 236):
        cv2.circle(page, (70, y), 18, (40, 40, 40), -1)
    page[:, :25] = page[-30:] = 25
    cv2.line(page, (60, 60), (110, 40), (60, 60, 60), 4)
    cv2.line(page, (0, height // 3), (width, height // 3 + 4), (225, 225, 225), 3)
    return page


def test_the_back_of_a_page_is_not_full_of_print():
    assert not is_full_of_print(back_of_a_page())


def test_a_tiny_image_is_reported_as_low_resolution(clean):
    assert "low_resolution" in assess(as_array(clean.resize((300, 424)))).warnings


@pytest.mark.parametrize("angle", [-3.0, 2.0])
def test_a_tilted_page_is_straightened(clean, angle):
    tilted = clean.rotate(angle, fillcolor="white", resample=Image.Resampling.BICUBIC)
    prepared = prepare(as_array(tilted))
    assert prepared.skew == pytest.approx(-angle, abs=0.5)
    assert abs(assess(prepared.image).skew) < 0.5


def test_the_same_correction_can_be_replayed_for_display(clean):
    tilted = as_array(clean.rotate(2.0, fillcolor="white"))
    prepared = prepare(tilted)
    shown = straighten(tilted, turn=0, skew=prepared.skew)
    assert abs(assess(shown).skew) < 0.5


def test_shadows_are_evened_out(clean):
    poor = as_array(degrade(clean, seed=4, level="poor"))
    before, after = assess(poor), assess(prepare(poor).image)
    assert after.contrast > before.contrast


def test_reads_every_frame_of_a_tiff(tmp_path):
    target = tmp_path / "two.tiff"
    first, second = Image.new("RGB", (60, 40), "white"), Image.new("L", (40, 60), "black")
    first.save(target, save_all=True, append_images=[second])
    assert count_frames(target) == 2
    assert load_frame(target, 2).shape == (60, 40, 3)


@pytest.mark.parametrize(("name", "kind"), [("photo.jpg", "MPO"), ("scan.png", "PNG")])
def test_other_pictures_are_one_page_whatever_else_they_hold(tmp_path, name, kind):
    """Phones put a small preview or a map of distances behind the photo."""
    photo, preview = Image.new("RGB", (400, 300), "white"), Image.new("RGB", (400, 300), "gray")
    photo.save(tmp_path / name, format=kind, save_all=True, append_images=[preview])
    with Image.open(tmp_path / name) as written:
        assert written.n_frames == 2
    assert count_frames(tmp_path / name) == 1
    assert load_frame(tmp_path / name, 1).min() == 255


def test_honours_the_camera_orientation_flag(tmp_path):
    target = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (60, 40), "white").save(target, exif=exif)
    assert load_frame(target, 1).shape[:2] == (60, 40)


@pytest.mark.parametrize(
    ("name", "mode"),
    [("a.jpg", "RGB"), ("a.jpg", "L"), ("a.png", "RGBA"), ("a.png", "P"), ("a.tif", "1")],
)
def test_a_very_large_picture_is_reduced_on_the_way(tmp_path, name, mode):
    """Reading needs 2,400 pixels a side. All of these would take gigabytes of memory."""
    picture = Image.new("L", (3000, 7300), 255)
    picture.paste(0, (0, 0, 3000, 2000))  # a dark band at the top
    exif = Image.Exif()
    exif[0x0112] = 6  # the camera was held sideways
    picture.convert(mode).save(tmp_path / name, exif=exif)

    frame = load_frame(tmp_path / name, 1)
    height, width = frame.shape[:2]
    assert 2400 <= width < 4800
    assert width / height == pytest.approx(73 / 30, abs=0.01)
    assert frame[height // 2, width - 100].max() < 20
    assert frame[height // 2, 100].min() > 235

    assert load_frame(tmp_path / name, 1, wanted=5000).shape[:2] == (3000, 7300)


def test_a_damaged_image_says_so(tmp_path):
    buffer = io.BytesIO()
    Image.effect_noise((200, 200), 60).save(buffer, "PNG")
    broken = tmp_path / "broken.png"
    broken.write_bytes(buffer.getvalue()[:900])
    with pytest.raises(DocumentError) as caught:
        load_frame(broken, 1)
    assert caught.value.code == "corrupt_file"


def test_an_image_with_too_many_pixels_is_refused(tmp_path):
    target = tmp_path / "huge.png"
    Image.new("1", (4000, 4000)).save(target)
    with pytest.raises(DocumentError) as caught:
        count_frames(target, max_pixels=1_000_000)
    assert caught.value.code == "image_too_large"
