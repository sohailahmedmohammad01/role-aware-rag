---
title: API Standards
allowed_roles: engineering
---
Use nouns for resource paths and put the major version in the path, for example /v1/orders. Every list endpoint is paginated, with a default page size of 50 and a maximum of 200.

Return errors in the problem details format. Every POST that creates a payment must accept an idempotency key, and the key is kept for 24 hours.

Public endpoints allow 100 requests per minute for each client. Announce a breaking change at least 6 months before removing the old version.
