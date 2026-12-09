# 0001. Record architecture decisions

- Status: Accepted
- Date: 2026-12-10

## Context
The project will be handed over to a client and may be maintained by other engineers.
Decisions made under Stage-1 constraints (demo payments, shared server) need to be
traceable.

## Decision
We keep ADRs in `docs/adr/`, numbered sequentially, using the Context / Decision /
Consequences structure.

## Consequences
Every non-obvious choice (infrastructure, data model, security, UX trade-offs) gets an
ADR in the same pull request that implements it.
