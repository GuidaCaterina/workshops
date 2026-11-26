# Workshop 3 supplied inputs

- `conversations.json` contains four simulated, alternating multi-turn conversations. They
  include progressive disclosure, corrections, follow-up questions, one verbose session, and a
  realistic 25-turn renovation case.
- `long_resident_message.txt` is a coherent 3,400-word property case file used to trigger the
  oversized-current-message policy under the default context limit.

The default `trim` strategy removes the oldest complete turns when the context is full. The
optional `summary` strategy follows Lecture 7's hybrid policy: moderately oversized history
is divided in half, with the older half summarized and the recent half retained. Severely
oversized history is trimmed directly. The same trimming fallback applies if the summarized
history still does not fit.

The first three conversations use 18–24 messages, equivalent to 9–12 complete exchanges. The
renovation case uses 50 messages, equivalent to 25 complete exchanges. These are coherent
back-and-forth conversations rather than unrelated questions: a smaller number of underlying
needs evolves through clarification and correction.
