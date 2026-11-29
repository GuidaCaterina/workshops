"""Local JSONL event log, as in workshop 7.

One line per chat turn in ``DATA_DIR/events.jsonl``: session and turn
number, the tools called with the chunks they returned (text, document and
pages), the validated citations, errors and timing. The Phase 6 test runner
finds the chunks behind each reply here. Settings are never written, so no
token or key reaches the log.
"""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class EventLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def write(self, event: dict[str, Any]) -> None:
        record = {"timestamp": datetime.now(UTC).isoformat(), **event}
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(line + "\n")
