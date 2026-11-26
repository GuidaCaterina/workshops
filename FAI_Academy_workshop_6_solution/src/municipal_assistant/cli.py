"""Unified application entry point for chat and document preparation."""

import argparse
import sys


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Municipal assistant and offline document preparation.",
        epilog="Without a subcommand, the existing chat arguments are accepted.",
    )
    commands = result.add_subparsers(dest="command")
    commands.add_parser("chat", help="Ask a question or start an interactive chat")
    commands.add_parser("documents", help="Inspect and prepare the document corpus")
    return result


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "documents":
        # Document preparation must not load model settings or remote clients.
        from .ingestion.commands import main as documents_main

        return documents_main(args[1:])
    if args and args[0] in {"-h", "--help"}:
        parser().parse_args(args)
        return 0

    from .chat_cli import main as chat_main

    return chat_main(args[1:] if args and args[0] == "chat" else args)
