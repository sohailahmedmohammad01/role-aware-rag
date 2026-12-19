---
title: Database Backup and Recovery
allowed_roles: engineering
---
The production PostgreSQL database takes a full backup at 02:00 every night and archives its write-ahead log every 5 minutes. Backups are kept for 35 days in a second region.

The recovery point objective is 5 minutes and the recovery time objective is 1 hour.

Practise a full restore on the first Monday of each quarter. Never restore over the live database. Restore to a new instance, check the row counts, and then switch the connection string.
