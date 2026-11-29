"""Local CPU OCR with RapidOCR in a terminable worker process.

Adapted from the workshop 5 ``ocr_backend.py``: the engine is imported only
inside a ``spawn`` worker, which works offline and is terminated on timeout
or error before one retry. Unlike workshop 5, the models are the ones
packaged with ``rapidocr`` itself, so no separate download step is needed.
"""

import multiprocessing
from dataclasses import dataclass
from typing import Protocol

TIMEOUT_SECONDS = 120
RETRIES = 1
# Lines below this score are mostly noise from pictures and logos. Workshop 5
# sent them to review; an upload has no reviewer, so they are not indexed.
MIN_LINE_SCORE = 0.5
# No "Global.max_side_len": RapidOCR's default limit reads the original scans
# correctly, while the 4096 used in workshop 5 garbled whole lines at 200 DPI.
ENGINE_PARAMETERS = {
    "Global.log_level": "error",
    "EngineConfig.onnxruntime.use_cuda": False,
    "EngineConfig.onnxruntime.use_dml": False,
}


@dataclass(frozen=True)
class OcrLine:
    """One recognised line and its box (x0, y0, x1, y1) in image pixels."""

    text: str
    box: tuple[float, float, float, float]

    @property
    def top(self) -> float:
        return self.box[1]

    @property
    def centre(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box
        return (x0 + x1) / 2, (y0 + y1) / 2


class OcrEngine(Protocol):
    def recognize(self, png: bytes) -> list[OcrLine]:
        """Return the recognised text lines of one image, in reading order."""
        ...


class OcrError(RuntimeError):
    """Raised when OCR fails or times out, after the retry."""


def _worker(connection, params) -> None:
    import socket

    def offline(*args, **kwargs):
        raise OSError("OCR runs offline with the packaged models")

    socket.socket.connect = offline
    try:
        from rapidocr import RapidOCR

        engine = RapidOCR(params=params)
        connection.send({"ok": True})
        while (png := connection.recv()) is not None:
            result = engine(png)
            texts = getattr(result, "txts", None) or ()
            scores = getattr(result, "scores", None) or ()
            boxes = getattr(result, "boxes", None)
            boxes = [] if boxes is None else boxes.tolist()
            if len(boxes) != len(texts):  # Keep the text even without positions.
                boxes = [[[0, n], [0, n], [0, n], [0, n]] for n in range(len(texts))]
            lines = [
                (str(text), _bounds(quad))
                for text, score, quad in zip(texts, scores, boxes)
                if score >= MIN_LINE_SCORE
            ]
            connection.send({"ok": True, "lines": lines})
    except Exception as exc:
        try:
            connection.send({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        except (OSError, EOFError):
            pass
    finally:
        connection.close()


def _bounds(quad: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [float(point[0]) for point in quad]
    ys = [float(point[1]) for point in quad]
    return min(xs), min(ys), max(xs), max(ys)


class RapidOcrEngine:
    """One reused worker; a timeout or an error terminates it before the retry."""

    def __init__(self):
        self._process = None
        self._connection = None

    def recognize(self, png: bytes) -> list[OcrLine]:
        errors = []
        for _ in range(RETRIES + 1):
            try:
                return self._recognize_once(png)
            except (OSError, EOFError, OcrError) as exc:
                errors.append(str(exc))
                self.close()
        raise OcrError("; ".join(errors))

    def _recognize_once(self, png: bytes) -> list[OcrLine]:
        if self._process is None:
            self._start()
        assert self._connection is not None
        self._connection.send(png)
        return [OcrLine(text, box) for text, box in self._receive("OCR")["lines"]]

    def _start(self) -> None:
        context = multiprocessing.get_context("spawn")
        self._connection, child = context.Pipe()
        self._process = context.Process(
            target=_worker, args=(child, ENGINE_PARAMETERS), daemon=True
        )
        self._process.start()
        child.close()
        self._receive("OCR engine start-up")

    def _receive(self, step: str) -> dict:
        assert self._connection is not None
        if not self._connection.poll(TIMEOUT_SECONDS):
            raise OcrError(f"{step} timed out after {TIMEOUT_SECONDS} seconds")
        response = self._connection.recv()
        if not response["ok"]:
            raise OcrError(response["error"])
        return response

    def close(self) -> None:
        if self._process is not None:
            if self._process.is_alive():
                self._process.terminate()
            self._process.join(timeout=5)
            if self._process.is_alive():
                self._process.kill()
                self._process.join(timeout=5)
            self._process.close()
            self._process = None
        if self._connection is not None:
            self._connection.close()
            self._connection = None
