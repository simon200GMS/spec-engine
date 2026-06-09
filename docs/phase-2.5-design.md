# Phase 2.5 — Lifecycle Foundation (Design)

> Goal: turn SpecForge from a document/CRUD app into a **flow engine**. The unit
> of value is the *handoff* and the *decision*, not the document. This phase adds
> the primitives that the timeline-compression mission depends on.

## Approved decisions

| # | Decision | Choice |
|---|----------|--------|
| A | Multi-tenancy = collaboration graph (participants per project), not isolated tenants | Yes |
| B | `Product` (the thing) 1:1 `Project` (the effort) now; schema ready for 1:many | Yes |
| C | Coarse `current_phase` + concurrent `ProjectStage` instances | Yes |
| D | AI agents = first-class Actors; may advance non-gated stages, never approve gates | Yes |
| E | Async: Celery/RQ + Redis (eager fallback when no broker) | Yes |
| F | Files → S3-compatible object storage (optional via env; local FS fallback in dev) | Yes |
| G | Repoint engineering FKs Product→Project: phased (Project is 1:1 with Product; resolve via Product.project) | Yes |

## Apps

- `accounts`: `Organization`, `OrganizationMembership`; `Profile.role` extended
  (owner/engineer/manager/admin + manufacturer/supplier/pm/sourcing/compliance).
- `pipeline` (new): `Project`, `ProjectParticipant`, `StageDefinition`,
  `ProjectStage`, `StageTransition`, `Gate`, `AgentIdentity`, `Event`,
  `Subscription`, `Notification`, `NotificationPreference`.

## Lifecycle stages

`IDEA → REQUIREMENTS → ENGINEERING → PROTOTYPING → MANUFACTURING_REVIEW →
SUPPLIER_SELECTION → COST_OPTIMIZATION → COMPLIANCE → PRODUCTION → LAUNCH`
plus `ON_HOLD`, `CANCELLED`, `COMPLETED`.

Multiple `ProjectStage` rows may be `active` simultaneously (concurrency); a
`StageDefinition.can_run_parallel_with` map encodes overlap. Gates require a human
approval (`Gate.decision`); agents may set a stage `ready_for_gate` but never approve.
SLA: `sla_due_at = entered_at + target_duration_days`; breaches emit events →
notifications. Every `StageTransition` timestamp feeds time-in-stage analytics.

## Access control

A user sees a project iff they (or their org) are a `ProjectParticipant`. No global
"manager sees all" — the platform-admin org sees all. `visible_projects` becomes one
indexed query on participants (with a fallback to legacy assignment/owner during cutover).

## Events & notifications

Transactional outbox: `Event` is written in the same transaction as the state change;
a worker fans out to `Notification` rows + email/etc. (eager/synchronous fallback when
no broker is configured). `Event.visibility` (project/internal/org) generalizes the
old `Discussion.internal_only` flag.

## Rollout (non-breaking)

1. Add Organizations + memberships; backfill default org per owner.
2. Add `Project` (OneToOne `Product`); backfill one Project per spec'd Product;
   seed `ProjectStage`s; set `current_phase` from `SpecReview.status`.
3. Backfill `ProjectParticipant` from `ProjectAssignment` + owner; switch
   `visible_projects`.
4. Emit events from key actions; notifications via worker (eager fallback now).
5. (Later) repoint engineering FKs Product→Project; move files to S3; deprecate
   `Product.status`.

Backfill/seed is idempotent in `manage.py bootstrap_pipeline`, run from `start.sh`.
