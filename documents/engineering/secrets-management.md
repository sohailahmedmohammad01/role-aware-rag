---
title: Managing Secrets
allowed_roles: engineering
---
Keep API keys and database passwords in the secrets manager, never in source code or chat. Services read them at startup through their own role.

Database credentials rotate every 30 days and third-party API keys rotate every 90 days. The rotation job runs on Sunday at 03:00.

If a secret reaches a Git repository, revoke it first and clean the history afterwards. Deleting the commit is not enough, because copies may already exist. Tell the platform team in the same hour.
