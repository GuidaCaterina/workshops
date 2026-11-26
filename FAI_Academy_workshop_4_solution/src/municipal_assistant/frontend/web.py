"""Local browser chat, using the standard library and the existing triage pipeline."""

import argparse
import json
import logging
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal, cast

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
        asset = ASSETS.get(self.path)
        if asset is None:
            self._json(404, {"error": "Not found."})
            return
        filename, content_type = asset
        self._reply(200, (STATIC / filename).read_bytes(), content_type)

    def do_POST(self) -> None:
        if not self._local_request():
            return
        if self.path != "/api/chat":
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
            body = self.rfile.read(length)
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
                    "error": "Invalid chat request. Send text and complete conversation turns."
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
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Open the Latentia assistant in your browser."
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--tracing", action="store_true", help="export Phoenix traces")
    args = parser.parse_args()
    if args.tracing:
        setup_tracing()
    with ThreadingHTTPServer(("127.0.0.1", args.port), ChatHandler) as server:
        print(f"Latentia chat: http://localhost:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
