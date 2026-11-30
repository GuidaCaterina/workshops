"""Local CPU OCR with RapidOCR in a terminable worker process.

Adapted from the workshop 5 ``ocr_backend.py``: the engine is imported only
inside a ``spawn`` worker, which works offline and is terminated on timeout
or error before one retry. Unlike workshop 5, the models are the ones
packaged with ``rapidocr`` itself, so no separate download step is needed;
as in workshop 5, ``verify_models`` checks them against the SHA-256 of the
official v3.9.2 catalogue (``rapidocr/default_models.yaml``).
"""

import hashlib
import importlib.util
import multiprocessing
from dataclasses import dataclass
from pathlib import Path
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

# The detector, recogniser and orientation classifier RapidOCR uses by default.
MODEL_SHA256 = {
    "PP-OCRv6_det_small.onnx": (
        "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f"
    ),
    "PP-OCRv6_rec_small.onnx": (
        "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"
    ),
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx": (
        "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c"
    ),
}
_spec = importlib.util.find_spec("rapidocr")
assert _spec is not None and _spec.origin is not None
MODELS_DIR = Path(_spec.origin).parent / "models"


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


def verify_models(models_dir: Path = MODELS_DIR) -> None:
    """Raise ``OcrError`` naming every OCR model that is missing or altered."""
    bad = [
        name
        for name, digest in MODEL_SHA256.items()
        if not (models_dir / name).is_file()
        or hashlib.sha256((models_dir / name).read_bytes()).hexdigest() != digest
    ]
    if bad:
        raise OcrError(
            f"OCR models missing or altered in {models_dir}: {', '.join(bad)}"
        )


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

    def __init__(self, timeout_seconds: float = TIMEOUT_SECONDS):
        self.timeout_seconds = timeout_seconds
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
        verify_models()  # As in workshop 5: never run on unverified models.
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
        if not self._connection.poll(self.timeout_seconds):
            raise OcrError(f"{step} timed out after {self.timeout_seconds:g} seconds")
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
