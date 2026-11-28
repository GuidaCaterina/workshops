# The workshop 8 agent uses the OpenAI Agents SDK from workshop 7

Workshops 1–6 call the model through hand-written fixed pipelines on the OpenAI Responses API, and only workshop 7 builds an agent, with the `openai-agents` SDK over Chat Completions. Workshop 8 builds its single agent on the workshop 7 approach, and makes document search one of the agent's tools instead of reusing the workshop 6 `rag_turn` pipeline. We chose this because on release day the models run on vLLM, where Chat Completions with tool calling is the most reliable path, and because workshop 7 was already tested with open-weight models of that kind.

## Consequences

From workshop 6 we reuse only the search over Qdrant, the context packing and the citation check, not its query rewriting or its pipeline. We do not reuse the workshop 7 coordinator with specialist agents.
