# The agent's prose is the reply, checked by the app without a formatter

Status: supersedes ADR 0003.

We remove the formatter call of ADR 0003. The single agent of ADR 0001 replies in prose, and that prose is the `reply` of `/chat`, next to the `citations` the app takes from the chunk metadata: the contract has nothing else. The formatter was a second model rewriting the first, and each of its mistakes became a fault of the app: on "list the cases" it first kept only the closing question, then returned an empty structured answer, then repeated the listed Cases as confirmed statements that the app dropped with a misleading note. Every new kind of reply needed a new field, new instructions and a special case in the release.

## Consequences

The app still enforces, in code, what does not depend on reading the prose: the citation check (only passages returned in the turn, document and page from the metadata); `get_case` only with a Case reference that Staff wrote; and a prudent reply in the app's words, stating each failed Case lookup, whenever the agent searched or read the Case service and neither a passage nor a Case read came back (the Case list counts only when no Case read failed). A reply citing a passage that was not returned gets the same prudent reply. A turn costs one model call less.

What the formatter enforced on each confirmed statement is now up to the instructions (`agent_instructions_v4`) and measured by the live smoke checks: that a statement about a Case comes from a record read in the turn, that a recorded inspection is not reported as a completed repair, that what the Resident reports stays attributed, and the three parts Confirmed / Not verified or unknown / Suggested next step. When a turn reads one Case and fails on another, the agent, not the app, must state the failure. We did not add a block of Case data written by the app to the reply: the reply stays the agent's text.
