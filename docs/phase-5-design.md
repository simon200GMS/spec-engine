# Phase 5 — Agent Runtime + Command Center (Design)

> The shift from "workflow tracker" to "AI operating system." Today agents run
> only when a human clicks a button, run alone, have no memory, and only suggest.
> Phase 5 makes them **autonomous (event/schedule-driven), stateful, tool-using,
> guard-railed, and auditable**, with a cross-project control plane. Humans are
> interrupted only at real decision gates.

## Hard prerequisite
Always-on agents need out-of-request execution. The previously-deferred **async
worker is now on the critical path.** Recommendation: **RQ + Redis** (Railway Redis
plugin + a `worker` service running `rq worker`; `rq-scheduler` for cron). A
DB-backed queue is the fallback if we want zero new infra, but Redis is cleaner.

## Approved-pending decisions
| # | Decision | Recommendation |
|---|----------|----------------|
| A | Queue tech | RQ + Redis (Railway worker service) |
| B | Default autonomy for all agents | **L1 SUGGEST** (safe); user raises per agent |
| C | Gate approvals | **Always human-only** — agents may *request*, never *decide* |
| D | Actions model | Every agent write goes through a Tool/Action registry (permission, cost, reversibility) |
| E | Dev fallback | Synchronous/eager execution when no broker (keep current behavior) |
| F | External email bridge (chase vendors off-platform) | Defer to Phase 7; in-app + notifications now |

## Components
1. **Agent runtime** — turns triggers into executed, logged agent runs.
2. **Trigger system** — event-driven, scheduled, manual.
3. **Autonomy + policy** — per-agent/per-project level + budgets + allow-lists.
4. **Tool/Action registry** — the only way agents mutate state; guard-railed.
5. **Agent memory + context builder** — stateful reasoning over live project data.
6. **Command Center** — cross-project read model: run ledger, needs-review inbox, cost, controls.

## Schemas (additive)

```
AgentTrigger
  agent        FK AgentIdentity
  kind         enum: event | schedule | manual
  verb         char   # for event kind: pipeline Verb (e.g. component.changed)
  cron         char   # for schedule kind
  project_scope enum: all | single ; project FK (nullable)
  enabled      bool
  dedupe_window_s int  # ignore duplicate triggers within window (idempotency)

AgentPolicy                     # autonomy & budget; project=null is the default
  agent        FK AgentIdentity
  project      FK Product (nullable)
  autonomy     enum: off(L0) | suggest(L1) | act_with_approval(L2) | auto_bounded(L3)
  monthly_budget_usd  decimal
  max_action_value_usd decimal  # e.g. agent may not commit > $X without a human
  allowed_actions     JSON [tool_key]

AgentRun                        # the ledger row per execution
  agent, project, trigger
  status       enum: queued | running | succeeded | failed | needs_review | cancelled
  trigger_event FK Event (nullable)
  inputs       JSON
  output_summary text
  confidence   float
  tokens_in, tokens_out  int
  cost_usd     decimal
  requires_human bool
  chain_depth  int             # loop guard (agent-triggered-by-agent)
  idempotency_key char unique
  error        text
  started_at, finished_at

AgentAction                     # a single tool call within a run
  run          FK AgentRun
  tool_key     char            # from the registry
  params       JSON
  state        enum: proposed | applied | approved | rejected | reverted
  result       JSON
  reversible   bool
  approved_by  FK User (nullable)   # required to apply when autonomy=L2
  applied_at

AgentMemory
  agent, project, key, value(JSON), updated_at   # unique(agent,project,key)
```

`AgentIdentity` (exists) gains: `tools` (allow-list), `default_autonomy`. Existing
`Event` is the trigger source; existing `Gate` stays human-only.

## Autonomy ladder
- **L0 OFF** — agent disabled.
- **L1 SUGGEST** — produces `Recommendation`s / posts findings; **no domain writes**.
- **L2 ACT-WITH-APPROVAL** — creates `AgentAction`s in `proposed`; a human approves → applied. (e.g. drafts + would-send an RFQ; sends only on approval.)
- **L3 AUTO-BOUNDED** — applies actions immediately *within guardrails* (allow-listed tools, under `max_action_value_usd`, never a gate), fully logged + reversible where possible.

## Tool/Action registry
Agents never call the ORM directly; they call registered tools, each with:
`key, description, params schema, permission (autonomy required), cost class,
reversible (bool), apply(fn), revert(fn)`. Examples: `bom.read`, `component.search`
(external API), `rfq.draft`, `rfq.send`, `task.create`, `recommendation.create`,
`gate.request` (allowed) — **`gate.decide` is NOT a tool** (structural human-only).

## Execution flow
```
1. Domain action emits Event (existing outbox, in-transaction).
2. Worker drains unfanned Events:
   a. notification fan-out (existing)
   b. match AgentTriggers on verb/scope -> enqueue AgentRun(queued) w/ idempotency_key
3. Scheduler enqueues schedule-kind triggers (cron).
4. Worker executes a run:
   - load AgentPolicy (resolve autonomy: project override else default)
   - budget check (fail-safe to needs_review if exceeded)
   - build context (live project state + AgentMemory)
   - provider call w/ tools (function-calling); deterministic checks where possible
   - produce actions: L1 record only; L2 propose; L3 apply-if-allowed
   - write AgentRun ledger + emit AgentIdentity-authored Events
   - low confidence or out-of-bounds -> requires_human=True -> Command Center inbox
```

## Guardrails (the safety net)
- **Budget caps** per agent/project/org; checked before every model/tool call.
- **Allow-listed actions** per autonomy level; value cap on commitments.
- **Human-only gates** — enforced by excluding `gate.decide` from the tool registry.
- **Idempotency** — dedupe key from (agent, trigger_event, params) prevents duplicate runs on event retries.
- **Loop guard** — `chain_depth` cap so agent-triggered events can't recurse infinitely.
- **Confidence floor** — below threshold → `needs_review` instead of acting.
- **Prompt hygiene** — redact secrets/PII before sending to the provider.
- **Global + per-agent kill switch**; every action reversible where the tool supports it.

## Command Center (data/endpoints; UI later)
Cross-project read model over `AgentRun` + `AgentAction`:
- **Action inbox** — `needs_review` + `proposed` actions ranked by impact × urgency.
- **Run ledger** — recent runs, status, confidence, cost.
- **Cost dashboard** — token/$ spend by agent/project vs. budget.
- **Controls** — set `AgentPolicy` autonomy/budget, enable/disable triggers, kill switch.

## How this kills delay
Event-driven means the instant a BOM line changes, the sourcing/cost/risk agents
run within seconds (not whenever someone remembers). Scheduled triggers drive
SLA chasing and periodic risk scans. Agents act 24/7 and only queue a human at a
gate — removing the human-initiation latency that sits on every routine step.

## Rollout (non-breaking)
1. Add models; register the 4 existing agents in the framework; seed default
   `AgentPolicy` at **L1 SUGGEST** + sensible `AgentTrigger`s (e.g. component.changed→cost/risk; rfq.sent→none; schedule risk every 6h).
2. Add Redis + a Railway `worker` service; wire `events.fan_out` to also enqueue
   matched agent runs (keep eager fallback for dev).
3. Build the Command Center read views + policy controls.
4. Let the user raise specific agents to L2/L3 once trusted.

## Open decisions to confirm
- Queue: **RQ+Redis** (rec) vs DB-queue (no new infra)?
- Default autonomy **L1** for all (rec) — agree?
- Which triggers ship on day 1 (component.changed, stage.entered, schedule:risk)?
- Monthly AI budget cap per project (e.g. $X) to seed guardrails?
