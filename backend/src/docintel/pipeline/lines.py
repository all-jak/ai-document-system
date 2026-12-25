"""Putting text boxes from a photograph into lines.

Paper is photographed at an angle and curls, so an amount on the right of a
receipt may sit level with the label of the next line. Every box shows how the
paper is tilted where it lies. A smooth slope fitted to all boxes lets each one be
followed back to the middle of the page, where heights can be compared.
"""

from __future__ import annotations

import numpy as np

_STEPS = 8
_SAME_LINE = 0.55
"""Boxes closer than this share of the smaller height are on one line."""


def group_lines(quads: np.ndarray) -> list[int]:
    """The line number, from the top, of each box given by its corners clockwise
    from the top left, as fractions of the page."""
    if not len(quads):
        return []
    left = quads[:, [0, 3]].mean(axis=1)
    right = quads[:, [1, 2]].mean(axis=1)
    middle = (left + right) / 2
    height = np.abs(quads[:, [2, 3], 1].mean(axis=1) - quads[:, [0, 1], 1].mean(axis=1))
    level = _level(left, right, middle)
    clusters = _cluster(level, height, quads[..., 0].min(axis=1), quads[..., 0].max(axis=1))
    ranked = sorted(clusters, key=lambda members: float(np.mean(level[members])))
    lines = [0] * len(quads)
    for number, members in enumerate(ranked):
        for member in members:
            lines[member] = number
    return lines


def _level(left: np.ndarray, right: np.ndarray, middle: np.ndarray) -> np.ndarray:
    """Each box's height once followed along the paper to the middle of the page."""
    width = np.maximum(right[:, 0] - left[:, 0], 1e-6)
    slope = (right[:, 1] - left[:, 1]) / width
    terms = np.column_stack([np.ones(len(middle)), middle - 0.5])
    keep = np.ones(len(middle), dtype=bool)
    field = np.zeros(3)
    for _ in range(3):
        weight = width * keep  # long boxes show the tilt best
        field = _fit(terms, slope, weight)
        error = np.abs(terms @ field - slope)
        limit = max(3 * float(np.average(error, weights=np.maximum(weight, 1e-9))), 0.01)
        keep = error <= limit
    x, y = middle[:, 0].copy(), middle[:, 1].copy()
    step = (0.5 - x) / _STEPS
    for _ in range(_STEPS):
        y += step * (field[0] + field[1] * (x + step / 2 - 0.5) + field[2] * (y - 0.5))
        x += step
    return y


def _fit(terms: np.ndarray, slope: np.ndarray, weight: np.ndarray) -> np.ndarray:
    # The penalty keeps a handful of short boxes from inventing a curl.
    penalty = np.diag([0.0, 0.003, 0.003]) * float(weight.sum())
    weighted = terms * (weight**2)[:, None]
    total = float((weight**2).sum()) or 1.0
    return np.linalg.lstsq(
        weighted.T @ terms / total + penalty / max(float(weight.sum()), 1e-9),
        weighted.T @ slope / total,
        rcond=None,
    )[0]


def _cluster(
    level: np.ndarray, height: np.ndarray, start: np.ndarray, end: np.ndarray
) -> list[list[int]]:
    """Join the closest boxes first. Boxes above one another never share a line."""
    count = len(level)
    pairs = sorted(
        (abs(float(level[i] - level[j])), i, j)
        for i in range(count)
        for j in range(i + 1, count)
        if abs(level[i] - level[j]) < _SAME_LINE * min(height[i], height[j])
    )
    cluster = {index: [index] for index in range(count)}
    for _, i, j in pairs:
        one, other = cluster[i], cluster[j]
        if one is other:
            continue
        gap = abs(float(np.mean(level[one]) - np.mean(level[other])))
        if gap >= _SAME_LINE * min(float(np.mean(height[one])), float(np.mean(height[other]))):
            continue
        if any(_stacked(start, end, a, b) for a in one for b in other):
            continue
        one += other
        for member in other:
            cluster[member] = one
    return list({id(members): members for members in cluster.values()}.values())


def _stacked(start: np.ndarray, end: np.ndarray, a: int, b: int) -> bool:
    shared = min(end[a], end[b]) - max(start[a], start[b])
    return shared > 0.2 * min(end[a] - start[a], end[b] - start[b])
