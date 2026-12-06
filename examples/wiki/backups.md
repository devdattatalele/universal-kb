---
title: Backups
tags: [operations, database]
type: concept
summary: When a backup is taken and how long it is kept
updated: 2026-02-01
---
A backup is taken before any schema change, and every night at 02:00.

The last seven nightly backups are kept. See [[uploads]] for what happens to a file that is in flight during a backup.
