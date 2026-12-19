---
title: Code Review Guide
allowed_roles: engineering
---
Every change needs one approval, and changes to payments or authentication need two. Reviewers respond within 4 working hours.

Keep a pull request under 400 changed lines. Split larger work into steps that can each be released safely.

Authors merge their own pull requests after approval. Tests must pass, and code coverage must not fall below 80 percent. Comments that start with "nit" are optional and never block a merge.
