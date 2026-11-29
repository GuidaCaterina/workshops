"""Tables inside scanned images: ruled grid lines and OCR lines placed in cells.

Adapted from the workshop 5 ``raster_grid`` and ``assign_atoms``: OpenCV
morphology finds the long horizontal and vertical lines of a bordered table,
and each OCR line goes to the cell that contains its centre. Workshop 5
needed a reviewer's annotation per table; here every ruled grid with at
least two rows and two columns of plausible size is a table, and its first
row is the header. Tables without ruling stay as OCR text.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from .ocr import OcrLine

LINE_TOLERANCE_PIXELS = 3
MIN_TABLE_WIDTH_FRACTION = 0.3
MIN_COLUMN_WIDTH_FRACTION = 0.03
MIN_ROW_HEIGHT_PIXELS = 15
LINE_COVERAGE = 0.5


@dataclass(frozen=True)
class Grid:
    """Cell boundaries in image pixels, top to bottom and left to right."""

    xs: list[float]
    ys: list[float]

    def holds(self, line: OcrLine) -> bool:
        """Whether the centre of an OCR line falls inside the table."""
        x, y = line.centre
        return self.xs[0] <= x <= self.xs[-1] and self.ys[0] <= y <= self.ys[-1]

    def within(self, other: "Grid") -> bool:
        return (
            other.xs[0] <= self.xs[0]
            and self.xs[-1] <= other.xs[-1]
            and other.ys[0] <= self.ys[0]
            and self.ys[-1] <= other.ys[-1]
        )

    def cell(self, x: float, y: float) -> tuple[int, int]:
        row = next(i for i in range(len(self.ys) - 1) if y <= self.ys[i + 1])
        column = next(i for i in range(len(self.xs) - 1) if x <= self.xs[i + 1])
        return row, column


def find_grids(png: bytes) -> list[Grid]:
    gray = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return []
    gray = gray.astype(np.uint8)
    height, width = gray.shape
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 5
    )
    horizontal = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(1, width // 8), 1)),
    )
    vertical = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(1, height // 40))),
    )
    # Ruling lines that touch belong to one table.
    joined = cv2.dilate(cv2.bitwise_or(horizontal, vertical), np.ones((5, 5), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    grids = []
    for x, y, w, h, _ in stats[1:count]:
        if w < width * MIN_TABLE_WIDTH_FRACTION:
            continue
        rows = np.count_nonzero(horizontal[y : y + h, x : x + w], axis=1)
        columns = np.count_nonzero(vertical[y : y + h, x : x + w], axis=0)
        ys = _clustered(np.flatnonzero(rows > w * LINE_COVERAGE) + y)
        xs = _clustered(np.flatnonzero(columns > h * LINE_COVERAGE) + x)
        if _plausible(xs, ys, width):
            grids.append(Grid(xs, ys))
    # A grid inside another (a ruled box in a cell) is part of the outer table.
    outer = [g for g in grids if not any(g is not o and g.within(o) for o in grids)]
    return sorted(outer, key=lambda grid: grid.ys[0])


def fill_cells(grid: Grid, lines: list[OcrLine]) -> list[list[str]]:
    """Cell texts row by row; a cell's lines are joined top to bottom.

    Lines outside the grid are ignored.
    """
    cells: dict[tuple[int, int], list[OcrLine]] = {}
    for line in lines:
        if grid.holds(line):
            cells.setdefault(grid.cell(*line.centre), []).append(line)
    table = []
    for row in range(len(grid.ys) - 1):
        values = []
        for column in range(len(grid.xs) - 1):
            found = sorted(cells.get((row, column), []), key=lambda ln: ln.top)
            values.append(" ".join(line.text.strip() for line in found))
        table.append(values)
    return [row for row in table if any(row)]


def _clustered(values) -> list[float]:
    groups: list[list[int]] = []
    for value in sorted(int(v) for v in values):
        if groups and value - groups[-1][-1] <= LINE_TOLERANCE_PIXELS:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [sum(group) / len(group) for group in groups]


def _plausible(xs: list[float], ys: list[float], width: int) -> bool:
    """Two rows and two columns at least, none thinner than text needs."""
    if len(xs) < 3 or len(ys) < 3:
        return False
    widths = [b - a for a, b in zip(xs, xs[1:])]
    heights = [b - a for a, b in zip(ys, ys[1:])]
    return (
        min(widths) >= width * MIN_COLUMN_WIDTH_FRACTION
        and min(heights) >= MIN_ROW_HEIGHT_PIXELS
    )
