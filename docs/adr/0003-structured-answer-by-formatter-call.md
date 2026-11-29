# The agent's answer is structured by a formatter call, then checked by the app

Status: superseded by ADR 0004.

ADR 0001 gives workshop 8 a single agent. We keep that single agent for the work (the read tools and the policy search, no coordinator, no specialists), and add one formatter call after it, adapted from the workshop 7 format repair: an agent definition without tools that turns the agent's reply in prose into an **Investigation** of **Facts** under a strict JSON schema, with reasoning off. The app then keeps only the Facts that the turn's tool calls support and writes the reply. We chose this because putting the schema in the agent's own calls made the release-day class of open-weight model (Qwen3.6-35B-A3B) answer at once without calling the tools, and asking it for JSON without the schema gave invalid JSON or loops.

## Consequences

A turn that used a tool costs one more model call; a turn without tool calls (a greeting, a clarification) skips the formatter, so its prose is not checked. A turn that prepared a **Proposal** skips it too: the app writes that reply from the Proposal's fields, not from the agent's prose. The confirmed/unknown separation is enforced by code only for what reaches `confirmed`: how the agent words a clarification, and how it words a Case Fact (an inspection is not a completed repair), still depend on the instructions.

Update (phase 5): that the agent asks which Case is meant is now enforced by code. A Case is read only with a Case reference that Staff wrote in the chat, never one picked from `list_cases`. With the Proposal tools added to the instructions, the model began to read every listed Case instead of asking.
