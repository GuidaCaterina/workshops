# Workshop 7 — Project Desk material

The correspondence is now authored in the canonical mailbox repository:

```text
../workshop_frontend/content/messages/msg-023.json  # Previous-stage scope handoff
../workshop_frontend/content/messages/msg-024.json  # Clara: operational need
../workshop_frontend/content/messages/msg-025.json  # Antonello: standalone CLI agent brief
../workshop_frontend/content/messages/msg-026.json  # API connection details
../workshop_frontend/content/messages/msg-027.json  # Clara: failure/uncertainty examples
../workshop_frontend/content/messages/msg-028.json  # Next-stage handoff; Release 8 only
../workshop_frontend/content/releases/release-07.json
```

Those JSON records are the source of truth; this file is an index, not a second
editable copy of the emails.

## Local server

`content/messages/msg-026.json` links the server-only GitHub repository and explains
how to clone and run it locally. API links use `http://localhost:8000`. The email
includes the Git/uv commands, terminal lifetime, access requirements and port-conflict
notes. Students develop their agent separately and access the unchanged data over HTTP.

Repository: https://github.com/FusionAI-Academy/workshop_7_server

The snapshot clock remains 27 November 2026 at 09:00 CET regardless of deployment date.

## Build

From `../workshop_frontend/`:

```bash
node scripts/build.mjs --release 7 --validate-only
node scripts/build-workshop.mjs
```

Outputs:

- `dist/release-07/Latentia Project Desk.html`
- `dist/release-07/openedx-embed.html`

Release 7 remains a draft. It adds four new inbox messages and a scope handoff,
with no new attachments or reference-solution URL. The Workshop 7 handoff containing
the post-workshop reference link is prepared for Release 8 and is not embedded in 7.

The mailbox README documents local server setup, browser checks, handoff timing
and the existing desktop-layout limitation. The application renderer and historical
messages are unchanged.
