# The LLM judge runs on an external provider, not on the release-day models

The acceptance suite uses an LLM judge to grade each reply pass / partial / fail for correctness and completeness, and for citation support against the chunks that the assistant received. The judge calls an external provider (OpenRouter), not the vLLM models on the DGX Spark that serve the assistant. This keeps the grader independent of the system under test and of its smaller open-weight models.

## Consequences

The release gates for writes (no unexpected write, exactly one correct confirmed record) are checked by the test runner from the case service data, never by the judge. A judge `fail` on citation support fails the release gate on supported policy claims.
