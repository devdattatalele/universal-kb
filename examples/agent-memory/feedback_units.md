---
name: feedback-units
description: State the unit with every number, after a timeout was read as seconds
metadata:
  type: feedback
---
State the unit with every number: write 500 ms, never 500.

**Why:** a timeout of 500 was read as seconds, and a job hung for eight minutes.
