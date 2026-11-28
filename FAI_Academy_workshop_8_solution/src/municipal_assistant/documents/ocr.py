"""Local CPU OCR with RapidOCR in a terminable worker process.

Adapted from the workshop 5 ``ocr_backend.py``: the engine is imported only
inside a ``spawn`` worker, which works offline and is terminated on timeout
or error before one retry. Unlike workshop 5, the models are the ones
packaged with ``rapidocr`` itself, so no separate download step is needed.
"""

import multiprocessing
from typing import Protocol

TIMEOUT_SECONDS = 120
RETRIES = 1
# Lines below this score are mostly noise from pictures and logos. Workshop 5
# sent them to review; an upload has no reviewer, so they are not indexed.
MIN_LINE_SCORE = 0.5
ENGINE_PARAMETERS = {
    "Global.log_level": "error",
    "Global.max_side_len": 4096,
    "EngineConfig.onnxruntime.use_cuda": False,
    "EngineConfig.onnxruntime.use_dml": False,
}


class OcrEngine(Protocol):
    def recognize(self, png: bytes) -> list[str]:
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
            lines = [
                str(text)
                for text, score in zip(texts, scores)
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


class RapidOcrEngine:
    """One reused worker; a timeout or an error terminates it before the retry."""

    def __init__(self):
        self._process = None
        self._connection = None

    def recognize(self, png: bytes) -> list[str]:
        errors = []
        for _ in range(RETRIES + 1):
            try:
                return self._recognize_once(png)
            except (OSError, EOFError, OcrError) as exc:
                errors.append(str(exc))
                self.close()
        raise OcrError("; ".join(errors))

    def _recognize_once(self, png: bytes) -> list[str]:
        if self._process is None:
            self._start()
        assert self._connection is not None
        self._connection.send(png)
        return self._receive("OCR")["lines"]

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
