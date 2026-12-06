---
name: project-dashboard
description: Which port the dashboard runs on, and why it moved
metadata:
  type: project
---
The dashboard runs on port 3001.

**Why:** the API took port 3000 in January, and two services on one port failed at start.

**How to apply:** use 3001 in every link and health check. See [[feedback-units]] for how to write the timeout.
