"""Turning a page image into words, using PP-OCR models on ONNX Runtime."""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import cast

import cv2
import numpy as np
from rapidocr import RapidOCR
from rapidocr.ch_ppocr_rec.typings import WordInfo
from rapidocr.main import RapidOCRError

from docintel.pipeline.image import is_full_of_print, prepare
from docintel.pipeline.layout import Page, PageSource, Word
from docintel.pipeline.lines import group_lines
from docintel.pipeline.scanned import ScannedLine, ScannedWord, typeface_of, words_in

DETECTION_SIDE = 1280
"""Text is located on a copy this large, then read from the full-size image.
On labelled invoices this finds the same values as the full size, about three
times faster."""

VOTING_LINES = 12
"""How many of the longest lines decide which way up the page is."""
CLEAR_VOTE = 0.6
"""A lead smaller than this share of all votes is settled by reading both ways."""
MAKES_SENSE = 0.85
"""Below this certainty a page is read the other way round as well. Every upright page of the
development photos and receipts was above 0.94, one that was upside down at 0.66."""
FEW_LETTERS = 12
"""If there is much on a page, but fewer letters than this make sense, it is illegible."""
MAX_UPENDED = 0.34
"""Boxes narrower than this share of their height are text running up the margin."""
MIN_SCORE = 0.5
_ORDINARY = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
"""Chinese print has wide forms of "(", ":" and "1", which the recogniser knows as well."""

_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _engine(threads: int) -> RapidOCR:
    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    return RapidOCR(
        params={
            "Global.log_level": "error",
            "Global.max_side_len": 2400,
            "Global.return_word_box": True,
            "Det.limit_type": "max",
            "Det.limit_side_len": DETECTION_SIDE,
            "EngineConfig.onnxruntime.intra_op_num_threads": threads,
        }
    )


def warm_up(threads: int = 2) -> None:
    """Load the models ahead of the first page."""
    _engine(threads)


def read_image(image: np.ndarray, number: int, threads: int = 2) -> Page:
    """Clean up one page image and read it.

    The page comes back upright: ``turn`` and ``skew`` record the rotation that
    was applied, and word positions refer to the rotated page. Something may be on it that
    can't be read. That makes it ``illegible`` rather than ``blank``.
    """
    height, width = image.shape[:2]
    prepared = prepare(image)
    warnings = prepared.quality.warnings
    found = None if "blank" in warnings else _recognise(prepared.image, threads)
    if _has_few_letters(found) and "blank" not in warnings:
        if is_full_of_print(prepared.image):
            warnings = (*warnings, "illegible")
        elif found is None or not _has_letters(found[1]):
            found, warnings = None, ("blank",)
    if found is None:
        return Page(number, width, height, PageSource.OCR, [], warnings=warnings, ocr_confidence=0)
    quads, readings, turn = found
    if turn:
        quads = _turn(quads, turn)
        if turn != 180:
            width, height = height, width

    typeface = typeface_of(readings)
    texts = [words_in(reading, typeface) for reading in readings]
    # The boxes reach beyond their texts, and so into those of the next column.
    exact = [
        _between(quad, words[0].start, words[-1].end)
        for quad, words in zip(quads, texts, strict=True)
    ]
    lines = group_lines(np.array(exact).reshape(-1, 4, 2))
    return Page(
        number=number,
        width=width,
        height=height,
        source=PageSource.OCR,
        words=[
            _on_page(word, quad, reading.certainty, line)
            for quad, reading, words, line in zip(quads, readings, texts, lines, strict=True)
            for word in words
        ],
        ocr_confidence=round(_certainty(readings), 4),
        warnings=warnings,
        turn=turn,
        skew=prepared.skew,
        digit=round(typeface.digit, 4),
    )


type Lines = tuple[np.ndarray, list[ScannedLine], int]


def _has_few_letters(found: Lines | None) -> bool:
    clear = [one.text for one in found[1] if one.certainty >= MAKES_SENSE] if found else []
    return sum(map(len, clear)) < FEW_LETTERS


def _has_letters(readings: Sequence[ScannedLine]) -> bool:
    """Whether there is more than dots. Punched holes are taken for them."""
    return any(char.isalnum() for reading in readings for char in reading.text)


def _recognise(image: np.ndarray, threads: int) -> Lines | None:
    """Find and read every line. Returns corners as fractions of the image, what was read
    there, and how far the page must turn clockwise to be upright.

    There may be lines of which none can be made out, but nothing at all is ``None``.
    """
    with _LOCK:
        engine = _engine(threads)
        resized, record = engine.preprocess_img(image)
        try:
            _, detected = engine.detect_and_crop(resized, record)
        except RapidOCRError:
            return None
        quads = np.asarray(detected.boxes, dtype=np.float32)
        turn = _page_turn(engine, resized, quads)
        quads = quads[[_elongation(quad, turn) > MAX_UPENDED for quad in quads]]
        if not len(quads):
            return None
        readings, turn = _read_lines(engine, resized, quads, turn)
    kept = [
        index
        for index, reading in enumerate(readings)
        if reading.text.strip() and reading.certainty >= MIN_SCORE
    ]
    if not kept:
        return np.empty((0, 4, 2)), [], 0
    height, width = resized.shape[:2]
    return (
        quads[kept].astype(np.float64) / (width, height),
        [readings[index] for index in kept],
        turn,
    )


def _read_lines(
    engine: RapidOCR, image: np.ndarray, quads: np.ndarray, turn: int
) -> tuple[list[ScannedLine], int]:
    """What the lines say with the page turned like this, or the other way round if that makes
    more sense."""
    found = _read(engine, image, quads, turn)
    if _certainty(found) >= MAKES_SENSE:
        return found, turn
    other = _read(engine, image, quads, (turn + 180) % 360)
    if _certainty(other) > _certainty(found):
        return other, (turn + 180) % 360
    return found, turn


def _read(engine: RapidOCR, image: np.ndarray, quads: np.ndarray, turn: int) -> list[ScannedLine]:
    crops = [_crop(image, quad, turn) for quad in quads]
    lines = engine.recognize_txt(crops)
    # The type that the library declares for them is that of the words themselves.
    word_places = cast("Sequence[WordInfo]", lines.word_results)
    readings = []
    for crop, text, score, places in zip(
        crops, lines.txts or (), lines.scores, word_places, strict=True
    ):
        steps = [step for word in places.word_cols for step in word]
        middles = tuple((step + 0.5) / places.line_txt_len for step in steps)
        height = crop.shape[0] / crop.shape[1]
        readings.append(ScannedLine(text.translate(_ORDINARY), float(score), middles, height))
    return readings


def _certainty(readings: Sequence[ScannedLine]) -> float:
    """The average score of a character."""
    weights = [len(reading.text) for reading in readings]
    if not any(weights):
        return 0.0
    return float(np.average([reading.certainty for reading in readings], weights=weights))


def _sides(quad: np.ndarray) -> tuple[float, float]:
    """Width and height of a text box as it lies on the image."""
    top, bottom = np.linalg.norm(quad[0] - quad[1]), np.linalg.norm(quad[2] - quad[3])
    left, right = np.linalg.norm(quad[0] - quad[3]), np.linalg.norm(quad[1] - quad[2])
    return max(float(max(top, bottom)), 1.0), max(float(max(left, right)), 1.0)


def _elongation(quad: np.ndarray, turn: int) -> float:
    """Width over height once the page is upright. Below 1 for text set on its side."""
    width, height = _sides(quad)
    return height / width if turn in (90, 270) else width / height


def _crop(image: np.ndarray, quad: np.ndarray, turn: int) -> np.ndarray:
    width, height = (round(side) for side in _sides(quad))
    corners = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    matrix = cv2.getPerspectiveTransform(quad, corners)
    line = cv2.warpPerspective(
        image, matrix, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    return np.ascontiguousarray(np.rot90(line, k=-turn // 90))


def _page_turn(engine: RapidOCR, image: np.ndarray, quads: np.ndarray) -> int:
    """How far the page must turn clockwise to be upright: 0, 90, 180 or 270.

    The orientation model is reliable on long lines but often takes a short number
    such as 0,99 for upside-down text, so the longest lines decide for the page.
    Faded print confuses it even there. The reader is surer of text the right way
    up, so it has the last word when the vote is split.
    """
    sides = [_sides(quad) for quad in quads]
    longest = sorted(range(len(quads)), key=lambda index: -max(sides[index]))[:VOTING_LINES]
    tall = sum(sides[index][1] > 1.5 * sides[index][0] for index in longest)
    quarter = 270 if tall > len(longest) / 2 else 0
    lines = [_crop(image, quads[index], quarter) for index in longest]
    _, classified = engine.cls_and_rotate(lines)
    votes = [
        (float(score) if label == "180" else -float(score)) * max(sides[index])
        for index, (label, score) in zip(longest, classified.cls_res or (), strict=True)
    ]
    reversed_ = sum(votes) > 0
    if abs(sum(votes)) < CLEAR_VOTE * sum(map(abs, votes)):
        as_is = np.mean(engine.recognize_txt(lines).scores or [0.0])
        turned = [np.ascontiguousarray(line[::-1, ::-1]) for line in lines]
        reversed_ = bool(np.mean(engine.recognize_txt(turned).scores or [0.0]) > as_is)
    return (quarter + 180) % 360 if reversed_ else quarter


def _turn(quads: np.ndarray, turn: int) -> np.ndarray:
    """Rotate corners with the page and start each box at its new top left."""
    x, y = quads[..., 0], quads[..., 1]
    turned = {90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}[turn]
    return np.roll(np.stack(turned, axis=-1), turn // 90, axis=1)


def _between(quad: np.ndarray, start: float, end: float) -> np.ndarray:
    """The corners of a part of a line, given by shares of its length."""
    top_left, top_right, bottom_right, bottom_left = quad
    top, bottom = top_right - top_left, bottom_right - bottom_left
    return np.array(
        [
            top_left + top * start,
            top_left + top * end,
            bottom_left + bottom * end,
            bottom_left + bottom * start,
        ]
    )


def _on_page(word: ScannedWord, quad: np.ndarray, certainty: float, line: int) -> Word:
    corners = _between(quad, word.start, word.end)
    x0, y0 = (float(value) for value in corners.min(axis=0))
    x1, y1 = (float(value) for value in corners.max(axis=0))
    return Word(word.text, x0, y0, x1, y1, round(certainty, 4), line=line)
