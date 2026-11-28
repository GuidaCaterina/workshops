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
