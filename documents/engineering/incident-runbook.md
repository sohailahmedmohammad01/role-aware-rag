---
title: Incident Response Runbook
allowed_roles: engineering
---
A severity 1 incident means customers cannot use the product. The on-call engineer must acknowledge the page within 5 minutes and open an incident channel. Post an update every 30 minutes until service is restored.

A severity 2 incident means a major feature is degraded. Acknowledge it within 15 minutes and post an update every hour.

Roll back first when an incident starts within 2 hours of a deployment. Investigate the cause after service is restored. Every severity 1 incident needs a blameless review within 5 working days.
