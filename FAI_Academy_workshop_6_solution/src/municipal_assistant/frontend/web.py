"""Local browser chat, using the standard library and the existing triage pipeline."""

import argparse
import json
import logging
import mimetypes
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal, cast
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, ValidationError

from ..assistant import answer_turn
from ..client import AssistantError
from ..config import ConfigurationError
from ..tracing import setup_tracing
from ..triage import ConversationState

STATIC = Path(__file__).with_name("static")
logger = logging.getLogger(__name__)
MAX_BODY = 1024 * 1024
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/chat.css": ("chat.css", "text/css; charset=utf-8"),
    "/chat.js": ("chat.js", "text/javascript; charset=utf-8"),
    "/crest.png": ("crest.png", "image/png"),
    "/documents.css": ("documents.css", "text/css; charset=utf-8"),
    "/documents.js": ("documents.js", "text/javascript; charset=utf-8"),
    "/tabs.js": ("tabs.js", "text/javascript; charset=utf-8"),
    "/native-review.js": ("native-review.js", "text/javascript; charset=utf-8"),
}


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str
    messages: list[Message]
    state: ConversationState | None


class ChatHandler(BaseHTTPRequestHandler):
    """Serve only chat assets and complete, non-streaming turns."""

    def _reply(self, status: int, body: bytes, content_type: str) -> None:
        # Drain bounded pending POST data before closing: Windows can reset a
        # connection with unread input and hide an otherwise valid error reply.
        if self.command == "POST" and not getattr(self, "_body_received", False):
            try:
                pending = min(
                    max(int(self.headers.get("Content-Length", "0")), 0), MAX_BODY
                )
                self.connection.settimeout(0.1)
                for _ in range(16):
                    if not pending:
                        break
                    chunk = self.rfile.read1(min(pending, 65536))
                    if not chunk:
                        break
                    pending -= len(chunk)
            except (OSError, ValueError):
                pass
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, value: dict) -> None:
        self._reply(
            status, json.dumps(value).encode(), "application/json; charset=utf-8"
        )

    def _local_request(self) -> bool:
        port = cast(ThreadingHTTPServer, self.server).server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if port == 80:
            hosts.update({"localhost", "127.0.0.1"})
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if host not in hosts or (origin is not None and origin != f"http://{host}"):
            self._json(
                403, {"error": "Only same-origin localhost requests are allowed."}
            )
            return False
        return True

    def do_GET(self) -> None:
        if not self._local_request():
            return
        path = urlsplit(self.path).path
        workshop = getattr(self.server, "document_workshop", None)
        if path.startswith("/api/documents") or path.startswith("/artifacts/"):
            if workshop is None:
                self._json(
                    503, {"error": "Il laboratorio documentale non è configurato."}
                )
                return
            try:
                if path == "/api/documents/native-review":
                    self._native_review()
                    return
                if path == "/api/documents":
                    self._json(200, workshop.state())
                    return
                if path.startswith("/api/documents/runs/"):
                    self._json(
                        200, workshop.run(path.removeprefix("/api/documents/runs/"))
                    )
                    return
                if path.startswith("/artifacts/"):
                    file = workshop.artifact(unquote(path.removeprefix("/artifacts/")))
                    content_type = (
                        mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                    )
                    if file.suffix in {".jsonl", ".txt", ".md", ".log"}:
                        content_type = "text/plain; charset=utf-8"
                    self._reply(200, file.read_bytes(), content_type)
                    return
            except (OSError, ValueError, KeyError):
                self._json(404, {"error": "Risultato o esecuzione non disponibile."})
                return
            self._json(404, {"error": "Not found."})
            return
        asset = ASSETS.get(path)
        if asset is None:
            self._json(404, {"error": "Not found."})
            return
        filename, content_type = asset
        self._reply(200, (STATIC / filename).read_bytes(), content_type)

    def do_POST(self) -> None:
        if not self._local_request():
            return
        if self.path not in {
            "/api/chat",
            "/api/documents/runs",
            "/api/documents/native-review",
        }:
            self._json(404, {"error": "Not found."})
            return
        if (
            self.headers.get("Content-Type", "").split(";")[0].strip()
            != "application/json"
        ):
            self._json(415, {"error": "Send an application/json request."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length > MAX_BODY:
            self._json(
                413,
                {"error": "Message history is too large. Refresh to start a new chat."},
            )
            return
        if length <= 0 or self.headers.get("Transfer-Encoding"):
            self._json(
                400, {"error": "A JSON request body with Content-Length is required."}
            )
            return
        try:
            self.connection.settimeout(30)
            self._body_received = True
            body = self.rfile.read(length)
            if self.path == "/api/documents/native-review":
                self._native_review(body)
                return
            if self.path == "/api/documents/runs":
                self._start_document_run(body)
                return
            request = ChatRequest.model_validate_json(body)
            history = [message.model_dump() for message in request.messages]
            if len(history) % 2 or any(
                message["role"] != ("user" if i % 2 == 0 else "assistant")
                for i, message in enumerate(history)
            ):
                raise ValueError("History must contain complete user/assistant turns.")
            if history and request.state is None:
                raise ValueError("Conversation history requires its accepted state.")
        except (ValidationError, ValueError, TimeoutError):
            self._json(
                400,
                {
                    "error": "Invalid chat request. "
                    "Send text and complete conversation turns."
                },
            )
            return

        try:
            conversation_id = (
                request.state.conversation_id if request.state else str(uuid.uuid4())
            )
            turn = request.state.turn_number + 1 if request.state else 1
            result = answer_turn(
                request.message,
                history,
                f"{conversation_id}:turn-{turn}",
                conversation_id=conversation_id,
                prior_state=request.state,
                turn_number=turn,
                context_strategy="trim",
            )
        except (ConfigurationError, ValueError) as exc:
            self._json(400, {"error": str(exc), "family": "configuration"})
            return
        except AssistantError as exc:
            self._json(502, {"error": str(exc), "family": exc.family})
            return
        except Exception:
            logger.exception("Unexpected chat failure")
            self._json(
                500,
                {"error": "The assistant could not complete this turn. Please retry."},
            )
            return
        self._json(
            200,
            {
                "answer": result["answer"],
                "messages": [
                    *result["messages"],
                    {"role": "assistant", "content": result["answer"]},
                ],
                "state": result["state"],
                "rag": result.get("rag"),
            },
        )

    def _start_document_run(self, body: bytes) -> None:
        from .documents import BusyError

        workshop = getattr(self.server, "document_workshop", None)
        if workshop is None:
            self._json(503, {"error": "Il laboratorio documentale non è configurato."})
            return
        try:
            request = json.loads(body)
            if not isinstance(request, dict) or set(request) != {"phase"}:
                raise ValueError("Indica soltanto il numero della fase da eseguire.")
            self._json(202, workshop.start(request["phase"]))
        except BusyError as exc:
            self._json(409, {"error": str(exc)})
        except (ValueError, TypeError) as exc:
            self._json(400, {"error": str(exc)})

    def _native_review(self, body: bytes | None = None) -> None:
        from .documents import BusyError
        from .native_review import ReviewConflict

        workshop = getattr(self.server, "document_workshop", None)
        if workshop is None:
            self._json(503, {"error": "Il laboratorio documentale non è configurato."})
            return
        try:
            request = None if body is None else json.loads(body)
            if body is not None and not isinstance(request, dict):
                raise ValueError("Richiesta di controllo non valida.")
            self._json(200, workshop.native_review(request))
        except (BusyError, ReviewConflict) as exc:
            self._json(409, {"error": str(exc)})
        except (OSError, ValueError, TypeError) as exc:
            self._json(400, {"error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Open the Latentia assistant in your browser."
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--tracing", action="store_true", help="export Phoenix traces")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--config", default="config/latentia-document-preparation.json")
    parser.add_argument(
        "--open", action="store_true", help="Apri il Workshop 5 nel browser"
    )
    args = parser.parse_args()
    if args.tracing:
        setup_tracing()
    with ThreadingHTTPServer(("127.0.0.1", args.port), ChatHandler) as server:
        from .documents import DocumentWorkshop

        server.document_workshop = DocumentWorkshop(args.root, args.config)
        url = f"http://localhost:{server.server_port}/#workshop-5"
        print(f"Latentia — Workshop 4 e 5: {url}", flush=True)
        if args.open:
            import webbrowser

            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.document_workshop.close()


if __name__ == "__main__":
    main()
