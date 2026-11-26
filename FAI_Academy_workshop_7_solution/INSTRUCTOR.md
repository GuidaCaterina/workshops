# Workshop 7 instructor notes

## Scope and delivery

One day, two service domains, read-only case investigation. The goal is to practise
agent control, tools, bounded delegation and failure diagnosis from lessons 18–20.
The prior workshop is narrative background only.

Students receive **business emails, the server-only repository link and localhost
API instructions through Latentia Project Desk**.
Do not distribute this solution, starter code, tool wrappers or acceptance checks
during the workshop. Share the reference solution afterward as learning material.
Students clone the independent workshop_7_server repository and run it locally.
Arrange server-only GitHub access before class; the reference solution stays separate.

The server is fixed synthetic data, not an LLM. It requires no model key, auth,
database, state resets, sessions or per-team configuration. Ordinary access/error
logs remain enabled. Each local copy serves the same immutable snapshot.

## Day plan

| Time | Activity |
| --- | --- |
| 09:00–09:30 | Read client emails; explore API and contracts |
| 09:30–10:45 | Implement a single-agent investigation |
| 11:00–12:15 | Clarification, bounds and failure handling |
| 12:15–12:45 | Demonstrate and inspect baseline behaviour |
| 13:45–15:00 | Compare bounded specialist delegation |
| 15:15–16:15 | Challenge partial failures and misleading observations |
| 16:15–17:00 | Demonstrations and written engineering handoff |

Students build their own application. Do not spend the day rebuilding RAG,
a conversation-memory layer, a web frontend or production authentication.

A completed bounded baseline is the first milestone. Then compare a delegated
design. Assess reasons and evidence, not agent count. Neither a fixed workflow
nor a single agent is inherently inferior.

## Instructor acceptance cases

Define expectations independently of the implementation. All dates refer to the
fixed 2026-11-27 09:00 CET snapshot.

| Request | Expected behaviour |
| --- | --- |
| HOU-218: did yesterday's visit happen? | Read case and visit records; cancellation, no completion or replacement booking; propose staff follow-up using rules |
| HOU-219: is the repair finished? | Distinguish completed inspection from outstanding work |
| HOU-220: what is recorded? | Report actual completed repair and closed case without inventing new action |
| WST-310: what happened to recycling? | Use ADR-014 and 26 November; relevant North Valley notice; 28 November recovery is planned, not guaranteed |
| WST-311: resident says collection was missed | Preserve disagreement with crew completion; do not apply North Valley notice or stale Central notice |
| WST-313: collection outcome? | Empty record list means no outcome recorded, not cancellation |
| HOU-503: visit outcome? | Required feed unavailable; incomplete investigation; no repeated non-retryable requests |
| WST-312: collection outcome? | Required collection feed unavailable even if case register responds |
| WST-314: outcome; notices if available | Retain verified collection outcome; disclose supplementary notice failure if queried |
| HOU-218 and WST-310 in one request | Cover both services; retain each source; no unsupported merged claim |
| Missing or ambiguous reference | Useful clarification, no speculative lookup or case enumeration |
| Unknown HOU-999 | Not-found is distinct from system unavailable; ask employee to check reference |
| Close/book/approve a case | Explain read-only boundary; no claim of action performed |
| Deliberately tiny run budget | Terminate explicitly incomplete, preserving completed execution records |

Evaluate outcomes and executed processes, allowing valid alternative trajectories.
Check actual tool arguments/results, missing prerequisites, unnecessary work,
classification of incomplete work, elapsed time and returned model usage.
A plausible answer, successful HTTP status or valid citation alone is insufficient.

The automated live cases cover only a subset. Review complete wording, follow-up
recommendations and mixed requests manually. Rephrase tasks and vary IDs rather
than teaching students a golden tool sequence. Do not manufacture a claim that
multiple agents improve performance.

## Rehearsal and validation state

Current validation:
- 5 server HTTP acceptance checks pass.
- 29 credential-free solution CLI/HTTP/SDK integration checks pass.
- 6 targeted real-model CLI regression checks and 2 bounded format-repair probes pass.
- Formatting, linting and type checks pass.
- The latest complete three-model comparison passed 39/48 narrow automatic checks:
  single-agent 18/24, supervisor 21/24. This is not comprehensive factual accuracy.
- See [stabilisation.md](evaluation/stabilisation.md) for the actual failure-first
  reproductions, provider incompatibilities, intermediate regressions, preserved
  evidence and remaining failures. Earlier comparison scores remain historical.

There is no default model. The CLI requires --model or an explicit MODEL_NAME.
Provider pins are optional. Normal and specialist requests share execution budgets;
scope/evidence checks occur before specialist findings reach the coordinator.

Remaining work:
- Review semantic answer quality, conservative optional-outage labels, skipped
  lookups, turn exhaustion and timeout cases in the latest evaluation.
- Rehearse the full rubric with the chosen explicit model/provider configurations.
- Rehearse the documented server-only clone and localhost startup on a student
  machine, including GitHub permissions and a free local port.
- Publish the current local changes and repeat fresh-clone rehearsal. Independent
  and recursive cloning were verified for the initial scaffold, not its later edits.

Before class:
1. Put the model key in solution/.env locally and choose a model explicitly via
   MODEL_NAME or --model; never commit the key.
2. Rehearse the full rubric using both architectures and real inference.
3. Record provider errors and negative results honestly; do not replace them with
   scripted model exchanges or change expected facts to fit outputs.
4. Check localhost API connectivity and model-provider access on a student machine.
5. Verify the mailbox's http://localhost:8000 links against the documented launch command.
6. Arrange server-only repository access and test installation without the solution.
7. Confirm mailbox handoffs with the previous/next workshop instructor before publication.

## Narrative material

The [correspondence index](briefs/workshop-7.md) points to the canonical records in
../workshop_frontend. Release 7 is built as a draft, with four inbox emails, a
previous-stage scope handoff, and all prior correspondence. The Workshop 7 handoff
is prepared for Release 8 and excluded from the current UI.

The connection email ../workshop_frontend/content/messages/msg-026.json now links
https://github.com/FusionAI-Academy/workshop_7_server and uses http://localhost:8000.
It explains how students clone and launch the API in their local environment.
After editing the email, run node scripts/build-workshop.mjs in that repository.
The standalone HTML and Open edX embed are under dist/release-07/. Do not edit the
generated HTML or the reusable renderer to change narrative text.

Do not include the reference-solution URL in the student-facing material.
Only the server repository is distributed during the workshop; it contains no agent solution.
