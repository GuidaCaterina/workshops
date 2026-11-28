# Latentia Civic Assistant (Workshop 8)

One FastAPI app that helps front-desk **Staff** answer housing repair enquiries.
See `TRACCIA.md` for the brief and `plan/` for the phase plan.

## Setup

```bash
uv sync --locked
cp .env.example .env   # then fill in real values in .env
```

## Run

```bash
uv run municipal-assistant --port 8000
curl http://127.0.0.1:8000/health
```

## Checks

```bash
uv run pytest            # live tests are skipped unless --run-live
uv run ruff check .
uv run ty check
```

## Dummy case service

Run this separate process in another WSL terminal, from this folder:

```bash
uv run dummy-case-service --host 127.0.0.1 --port 8001
```

It reads the synthetic Bearer token from `WORKSHOP_API_TOKEN` in the
environment or project `.env`; startup fails if the token is missing.
Alternatively supply `--token synthetic-local-token`. Use the same token
in the assistant, with `WORKSHOP_API_URL=http://127.0.0.1:8001`.

The four contract routes are `GET /cases`, `GET /cases/{case_reference}`,
`POST /cases` (title and report), and
`POST /cases/{case_reference}/follow-ups` (note). Every request requires
`Authorization: Bearer <token>`, including the following dummy-only controls:

- `PUT /_dummy/availability` with `{"available": false}` makes all four
  contract routes return 503 without changing records. Send `true` to recover.
- `POST /_dummy/reset` restores the initial synthetic Cases and availability,
  even during an outage.

Records live in memory. Restarting also restores the packaged `cases.json`
fixtures, including an inspection awaiting repair and a saved Follow-up.
Run one process/worker so all requests share that memory. Host and port are
configurable; the default port 8001 differs from the assistant's 8000.

The HTTP tests launch the real service on an ephemeral local port, adapted
from the Workshop 7 server tests. Run just these checks with:

```bash
uv run pytest tests/test_dummy_case_service.py
```
