# Workshop 7 — Investigating municipal cases with agents

**Reference solution for instructors and post-workshop student learning.**

This standalone workshop concerns agents, bounded tool use, delegation and failures
(Lectures 18–20). It shares the Latentia narrative, but requires no earlier workshop.

## Repositories

- Reference solution: https://github.com/FusionAI-Academy/FAI_Academy_workshop_7_solution
- Independent API server: https://github.com/FusionAI-Academy/workshop_7_server

The `server/` directory is a Git **submodule**, not a copied directory or subtree.
It contains no solution code. Students clone that repository independently to run
the municipal API locally, without access to this reference solution.

```bash
git clone --recurse-submodules https://github.com/FusionAI-Academy/FAI_Academy_workshop_7_solution.git
cd FAI_Academy_workshop_7_solution
# If already cloned without submodules:
git submodule update --init --recursive
```

During the workshop, students receive the business brief, the server-only repository
link and localhost API instructions through Latentia Project Desk. No agent starter,
client wrapper, evaluation harness or solution is supplied, so students can develop
and evaluate their own approach.

After the workshop, this repository will be shared with students as learning material.
Use it to explore the implementation, compare the single-agent and supervisor designs
with your own solution, and inspect their execution limits and failure handling.
It illustrates one approach, not the only valid architecture.

## Run

In one terminal:

```bash
cd server
uv sync --frozen --no-dev
uv run --frozen --no-dev main.py --host 127.0.0.1 --port 8000
```

In another terminal, follow [solution/README.md](solution/README.md).
The solution communicates only through HTTP; it never reads server fixtures.

[INSTRUCTOR.md](INSTRUCTOR.md) contains the day plan, acceptance expectations and
validation limitations. The server README contains standalone hosting instructions.

## Updating the submodule

Develop the API in its own checkout or on a branch inside `server/`. Push its commit
to the server repository first. Then check out that commit in `server/`, stage
the submodule pointer here, and commit/push the solution. Never commit a pointer
to a server revision that collaborators cannot fetch.

In the original development layout, the independent server checkout is
`../workshop_7_server/`. It and `server/` are separate working copies, not
automatically synchronised directories. Share commits through the server remote.

## Access and release timing

Both repositories are initially private. During the workshop, grant students access
only to the server repository so they can run their own localhost API. Release the solution
repository separately after the workshop for study and comparison; sharing the server
does not require releasing the solution early. Neither repository contains real
resident data.
