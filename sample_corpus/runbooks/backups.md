---
title: Catalog backups
updated: 2026-09-02
tags: [sample, runbook]
---
# Catalog backups

## Daily routine
### Retention policy

The workshop keeps a backup for fourteen days before rotation.

### Restore check

Open the restored catalog and confirm that yesterday's equipment entry exists.

```text
# This line is an example inside a fence, not a section heading.
restore_example --dry-run
```
