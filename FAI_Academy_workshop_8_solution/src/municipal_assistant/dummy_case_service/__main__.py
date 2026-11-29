"""Run the Dummy case service separately from the assistant."""

import argparse

import uvicorn

from ..config import load_settings
from .app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Latentia Dummy case service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument(
        "--token",
        default=load_settings().workshop_api_token,
        help="synthetic Bearer token (default: WORKSHOP_API_TOKEN from environment/.env)",
    )
    args = parser.parse_args()
    if not args.token or not args.token.strip():
        parser.error("set WORKSHOP_API_TOKEN or supply --token with a synthetic token")
    uvicorn.run(create_app(args.token), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
