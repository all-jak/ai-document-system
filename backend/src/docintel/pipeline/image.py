"""Loading page images, judging their quality, and cleaning them up for OCR."""

from __future__ import annotations

import warnings
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from docintel.pipeline.errors import DocumentError

MAX_PIXELS = 120_000_000
WORKING_SIDE = 2400
SMALL_SIDE = 1200
LOW_RESOLUTION_SIDE = 700
BLANK_CONTRAST = 0.06
LOW_CONTRAST = 0.35
BLURRY = 0.55
FULL_OF_PRINT = 0.1
"""How much of a page has something on it if there is more than a signature or a fold. An invoice
with a single item covers 0.12, however blurred it is."""
MAX_SKEW = 5.0
WHITE = (255, 255, 255)


@dataclass(frozen=True)
class Quality:
    contrast: float
    """How much darker the ink is than the paper around it, from 0 to 1."""
    sharpness: float
    """How abruptly ink edges fall off relative to that contrast."""
    skew: float
    """Counter-clockwise rotation, in degrees, that would level the text."""
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class Prepared:
    image: np.ndarray
    skew: float
    quality: Quality


@contextmanager
def _open(path: Path, max_pixels: int) -> Generator[Image.Image]:
    damaged = DocumentError("corrupt_file", "The image is damaged and can't be opened.")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            with Image.open(path) as image:
                if image.width * image.height > max_pixels:
                    raise DocumentError(
                        "image_too_large",
                        f"The image is {image.width} × {image.height} pixels, which is more "
                        "than can be processed.",
                    )
                yield image
        except Image.DecompressionBombError as error:
            raise DocumentError("image_too_large", "The image has too many pixels.") from error
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError) as error:
            raise damaged from error


def count_frames(path: Path, max_pixels: int = MAX_PIXELS) -> int:
    """How many pages the image file holds. Only a TIFF can have more than one: the second
    picture in the file of a phone is a preview or a map of distances."""
    with _open(path, max_pixels) as image:
        return int(getattr(image, "n_frames", 1)) if image.format == "TIFF" else 1


def load_frame(path: Path, number: int, wanted: int = WORKING_SIDE) -> np.ndarray:
    """One frame (counted from 1) as an upright BGR image on white.

    A picture that is at least twice as large as ``wanted`` is made smaller at once. At the
    largest size that is accepted, it would otherwise take two gigabytes on the way.
    """
    with _open(path, MAX_PIXELS) as image:
        image.seek(number - 1)
        frame = ImageOps.exif_transpose(_reduced(image, wanted))
        if frame.mode.startswith("I;16") or frame.mode == "I":
            deep = np.asarray(frame, dtype=np.float32)
            frame = Image.fromarray((deep / max(deep.max(), 1) * 255).astype(np.uint8))
        if frame.mode in ("RGBA", "LA", "PA") or "transparency" in frame.info:
            frame = frame.convert("RGBA")
            paper = Image.new("RGBA", frame.size, "white")
            frame = Image.alpha_composite(paper, frame)
        return cv2.cvtColor(np.asarray(frame.convert("RGB")), cv2.COLOR_RGB2BGR)


def _reduced(image: Image.Image, wanted: int) -> Image.Image:
    share = wanted / max(image.size)
    if share < 1:  # a JPEG can be decoded at half its size, or a quarter
        image.draft(None, (round(image.width * share), round(image.height * share)))
    factor = max(image.size) // wanted
    if factor < 2:
        return image
    image.load()  # which turns a TIFF the right way up, and nothing else
    turned = image.getexif().get(ExifTags.Base.Orientation)
    if image.mode in ("1", "P", "PA"):  # there is nothing between two of their colours
        image = image.convert("RGBA" if image.has_transparency_data else "RGB")
    small = image.reduce(factor)
    if turned:
        small.getexif()[ExifTags.Base.Orientation] = turned
    return small


def _ink(gray: np.ndarray) -> np.ndarray:
    """How much darker each pixel is than the paper around it, ignoring shadows."""
    size = max(15, round(max(gray.shape) / 60) | 1)
    small = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (size // 2 | 1, size // 2 | 1))
    paper = cv2.blur(cv2.dilate(small, kernel), (size, size))
    paper = cv2.resize(paper, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    return cv2.subtract(paper, gray)


def _find_skew(ink: np.ndarray, threshold: float) -> float:
    """Tilt the page until text lines are sharpest in the row-by-row profile."""
    scale = min(1.0, 700 / max(ink.shape))
    small = cv2.resize(ink, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    marks = (small > threshold * 0.4).astype(np.float32)
    height, width = marks.shape

    def crispness(angle: float) -> float:
        turn = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
        profile = cv2.warpAffine(marks, turn, (width, height)).sum(axis=1)
        return float(np.square(np.diff(profile)).sum())

    level = crispness(0.0)
    coarse = max(np.arange(-MAX_SKEW, MAX_SKEW + 0.1, 0.5), key=crispness)
    best = float(max(np.arange(coarse - 0.4, coarse + 0.45, 0.1), key=crispness))
    if abs(best) >= MAX_SKEW or crispness(best) < level * 1.08:
        return 0.0
    return round(best, 2)


def _assess(gray: np.ndarray, ink: np.ndarray) -> Quality:
    edges_from = 99.5
    strongest = float(np.percentile(ink, 99.5))
    # Seven lines of text cover less than half a percent of a page, and a single one only a
    # tenth of that. On a blank scan both numbers are the same, because there is only noise.
    few_words = float(np.percentile(cv2.GaussianBlur(ink, (3, 3), 0), 99.97))
    if few_words > 2 * strongest:
        strongest, edges_from = few_words, 99.99
    contrast = strongest / 255
    if contrast < BLANK_CONTRAST:
        return Quality(contrast, 0.0, 0.0, ("blank",))
    edges = np.abs(cv2.Laplacian(gray, cv2.CV_32F))
    sharpness = float(np.percentile(edges, edges_from)) / strongest
    warnings_ = []
    if max(gray.shape) < LOW_RESOLUTION_SIDE:
        warnings_.append("low_resolution")
    if contrast < LOW_CONTRAST:
        warnings_.append("low_contrast")
    if sharpness < BLURRY:
        warnings_.append("blurry")
    return Quality(contrast, sharpness, _find_skew(ink, strongest), tuple(warnings_))


def assess(image: np.ndarray) -> Quality:
    """Measure contrast, sharpness and tilt, and name anything that will hurt OCR."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return _assess(gray, _ink(gray))


def is_full_of_print(image: np.ndarray) -> bool:
    """Whether there is much on a page, no matter if it can be read.

    The edges don't count: they show holes, staples and shadows on empty pages as well.
    """
    ink = cv2.GaussianBlur(_ink(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)), (0, 0), 1.5)
    height, width = ink.shape
    middle = ink[height // 10 : height - height // 10, width // 10 : width - width // 10]
    marks = (middle > BLANK_CONTRAST * 255).astype(np.float32)
    places = cv2.resize(marks, (20, 28), interpolation=cv2.INTER_AREA)
    return float((places > 0.01).mean()) >= FULL_OF_PRINT


def straighten(image: np.ndarray, turn: int, skew: float) -> np.ndarray:
    """Apply a page's stored rotation, so it is shown exactly as it was read."""
    if turn:
        image = np.ascontiguousarray(np.rot90(image, k=-turn // 90))
    if skew:
        height, width = image.shape[:2]
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), skew, 1.0)
        image = cv2.warpAffine(
            image, matrix, (width, height), flags=cv2.INTER_CUBIC, borderValue=WHITE
        )
    return image


def prepare(image: np.ndarray) -> Prepared:
    """Fix only what is wrong with the page: size, tilt, shadows and faint ink."""
    side = max(image.shape[:2])
    if side > WORKING_SIDE or side < SMALL_SIDE:
        scale = WORKING_SIDE / side if side > WORKING_SIDE else min(2.0, SMALL_SIDE / side)
        method = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=method)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ink = _ink(gray)
    quality = _assess(gray, ink)
    if "blank" in quality.warnings:
        return Prepared(image, 0.0, quality)
    if "low_contrast" in quality.warnings:
        gain = min(0.85 / quality.contrast, 5.0)
        boosted = 255 - cv2.convertScaleAbs(cv2.GaussianBlur(ink, (3, 3), 0), alpha=gain)
        image = cv2.cvtColor(boosted, cv2.COLOR_GRAY2BGR)
    return Prepared(straighten(image, 0, quality.skew), quality.skew, quality)
