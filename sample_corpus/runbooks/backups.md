---
title: Backups
updated: 2026-09-02
tags: [sample, runbook]
---
# Backups

## Daily routine
### How long they stay

Backups stay for 14 days. Then they are gone.

### Restore check

Open the restored catalog and confirm that yesterday's equipment entry exists.

```text
# This line is an example inside a fence, not a section heading.
restore_example --dry-run
```
