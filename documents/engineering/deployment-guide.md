---
title: Deployment Guide
allowed_roles: engineering
---
Production deployments run from Monday to Thursday between 10:00 and 16:00. Friday deployments need approval from the engineering manager.

Each release goes to 5 percent of traffic for 20 minutes, then 50 percent for 20 minutes, then everyone. The pipeline rolls back automatically when the error rate goes above 2 percent.

Database migrations must be backward compatible with the previous release. Deploy the migration first, then the code that uses it. Remove old columns in a later release.
