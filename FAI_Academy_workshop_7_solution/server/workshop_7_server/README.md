# Latentia Municipal Systems — Workshop 7 server

Standalone, read-only municipal API for an agents workshop. This repository
contains **no agent implementation, model credentials or reference solution**.
All data are synthetic. No authentication, database, GPU or model service is needed.

## Start

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync --frozen --no-dev
uv run --frozen main.py
```

Open http://127.0.0.1:8000/docs for interactive endpoint documentation, or
http://127.0.0.1:8000/openapi.json for the machine-readable contract.

The documentation UI loads Swagger assets from a CDN. The API and OpenAPI JSON
work without that CDN or an internet connection once dependencies are installed.

To serve other machines on a trusted classroom network:

```bash
uv run --frozen main.py --host 0.0.0.0 --port 8000
```

Give students `http://TEACHER_LAN_IP:8000/docs`, **not** 0.0.0.0 or localhost.
Permit inbound TCP 8000 and check the connection from a second machine.
For remote access use an approved HTTPS reverse proxy. This intentionally unauthenticated
synthetic service is not a production deployment. It exposes neither files nor writes.

If teacher hosting fails, clone this repository alone and run the same command locally.
Change only the API base URL in your application.

## Contract

| GET endpoint | Inputs |
| --- | --- |
| /health | None; connection check and snapshot clock |
| /cases | Optional `service=repairs\|waste`; discover synthetic references |
| /cases/{reference} | Exact case reference |
| /repairs/{reference}/visits | Exact repair reference |
| /collections | Required `address_id` and ISO `date` |
| /service-notices | Required `service`, `area` and ISO `date` |
| /service-rules/{service} | `repairs` or `waste` |

The business clock is fixed at **2026-11-27 09:00 CET**. Use that date to interpret
"yesterday"; your computer's current date is irrelevant. /cases provides addresses
and event dates. Known areas are North Valley, Central and East Ridge.

Successful responses contain `status=ok`, `as_of`, `source` and typed `data`.
HTTP errors contain `status`, `message` and `retryable`.

- **404 / not_found:** unknown reference or address.
- **409 / wrong_service:** a known case is not a repair case.
- **422 / invalid_request:** missing, invalid or extra query parameters.
- **503 / unavailable:** a known feed cannot supply evidence.
- **405:** writes are unsupported.
- Empty result lists mean **no matching record**, not proof that an event did not happen.

Three stable outages are intentional: visits for HOU-503, collections for ADR-099,
and notices for East Ridge. They return `retryable=false` and never recover on retry.
Other feeds remain accessible. No sessions, scenarios, resets or per-team state exist.
The fixtures are fixed backend data, not simulated model responses.

Do not treat a resident report as a verified outcome, a planned date as a guarantee,
or a completed inspection as a completed repair. Operational guidance is available
through /service-rules; it applies only to this integration pilot.

## Operations

Uvicorn writes ordinary access and error logs to the terminal. Unavailable feeds
also emit warning logs. There is no persistent audit subsystem or telemetry export.
Startup validates the JSON data using Pydantic. Stop with Ctrl-C; no cleanup/reset
is necessary. Dataset files are resolved relative to the server, not the caller's directory.

## Acceptance checks

```bash
uv sync --frozen
uv run pytest -q
uv run ruff format --check .
uv run ruff check .
uv run ty check
```

Tests start a real server on loopback and exercise multi-endpoint investigations,
absence versus outages, service/date/area filtering, invalid inputs, prohibited writes
and concurrent readers. They do not invoke or mock an LLM.
