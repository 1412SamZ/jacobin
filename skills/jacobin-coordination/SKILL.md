---
name: jacobin-coordination
description: Coordinate multi-Agent engineering work when each Agent has one primary Skill, a bounded write/read domain, structured handoffs, and measurable collaboration cost.
---

# Agent Coordination Runtime

推荐的输入顺序是：`jacobin-scope` 的范围契约 → `jacobin-acceptance` 的验收契约 → 执行与验证 Agent。协调层不替代这两个契约层，也不直接实现业务代码。

协调器必须把 `scope_contract` 和 `acceptance_contract` 作为下游硬输入。下游不得用旧任务、示例或自己的领域偏好替换当前 `task_id` 的目标；如果交接内容与当前目标不一致，发送 `decision.requested` 或 `blocked`，而不是继续实现。

Use this skill when the Jacobin entrypoint selects workers automatically, or the user requests multi-Agent coordination, Skill-Agent evaluation, or runtime handoffs. A routing decision is not an assignment: register planned owners, dispatch within available capacity and report actual worker IDs only on tool success. A user instruction to work alone forbids all creation and reuse, including for review. This layer does not implement business code or perform domain review.

## Non-negotiable ownership

Register each participating Agent with exactly one primary Skill, one responsibility, one write/read domain, one upstream input, one downstream consumer, and one acceptance owner. A coordinator may route work and resolve conflicts, but must not silently take over another Agent's responsibility. If a single Agent is doing multiple primary roles, report the run as `not_1_to_1`.

Before dispatch, create a small registry containing:

```text
agent_id / primary_skill / responsibility / read_scope / write_scope
upstream / downstream / acceptance_owner / status
```

Reject overlapping write scopes unless the coordinator records an explicit lock and merge owner. A domain Skill that is not applicable must emit `not_applicable` and stop; do not turn it into a generic reviewer by implication.

## Runtime handoff protocol

Send every handoff as a versioned event envelope. Use [references/event-schema.md](references/event-schema.md). At minimum, separate `facts`, `assumptions`, `inferences`, `artifacts`, `acceptance`, `risks`, `blockers`, and `next_action`. Long prose may accompany an event, but cannot replace its fields.

Required event types are `task.assigned`, `artifact.ready`, `finding.reported`, `decision.requested`, `verification.completed`, `blocked`, `superseded`, and `handoff.acknowledged`. Requirement work also supports `inference.proposed` and `clarification.requested`.

The receiver must acknowledge each handoff as `accepted`, `rejected`, or `blocked`. `accepted` means the artifact was received, not that the task passed. When a newer artifact replaces an older one, emit `superseded` with both versions. Never use an unversioned stale finding as release evidence.

Every handoff must include `task_identity`, `source_request`, `input_artifact_versions`, and `target_consumer`. The receiver records whether it used, rejected, or superseded each candidate inference; delivery alone is not evidence of useful collaboration.

For local runs, store events as one JSON object per line under a run directory such as `run/events/events.jsonl`; use `scripts/record_event.py` to validate and append an event. Do not store secrets, credentials, or full private reasoning in events.

## Dispatch and acceptance loop

1. Freeze the user goal, non-goals, permissions, and acceptance gates.
2. Register Agents and verify 1:1 ownership before dispatch.
3. Dispatch only artifacts whose upstream dependencies are ready.
4. Require a structured handoff and receiver acknowledgement.
5. Run verification against the same acceptance gates for every candidate.
6. Record conflicts, waiting, retries, rework, and decisions as events.
7. Stop or reduce parallelism when coordination cost exceeds the user-approved limit or when quality gates fail.

关闭任务前逐个核对派工包的事件链：`task.assigned → artifact.ready → handoff.acknowledged → verification.completed`。缺少中间事件时，不能把该包计入已交付或一次验收通过；如果某个环节确实不适用，必须记录 `not_applicable` 及理由。`handoff.acknowledged` 只证明接收，不证明质量通过；最终状态仍以验收契约为准。

Do not claim collaboration improved efficiency from Agent count, document length, or a final green test alone.

## Efficiency and quality measurement

Measure the metrics in [references/metrics-schema.md](references/metrics-schema.md), at least:

- total wall time;
- active work time and waiting/coordination time;
- retry and rework counts;
- first-pass acceptance rate;
- evidence rate;
- handoff acknowledgement and downstream adoption rate;
- critical findings and final acceptance;
- token/tool-call cost when the runtime exposes it.

Use comparable runs whenever claiming improvement. The minimum useful comparison is: single Agent without the selected Skills, single Agent with them, and 1:1 multi-Agent coordination with this protocol. Keep input, permissions, environment, acceptance gates, and time boundary fixed. If a denominator or baseline is missing, mark the metric `unknown` and do not infer a speedup.

Default stop rule: if quality is not higher and coordination overhead is greater than 25% of wall time, do not add more Agents. This is a provisional threshold, not a user success definition.

## Output

Return a compact coordination report with:

1. registry and ownership conflicts;
2. event/handoff counts and blocked items;
3. quality and efficiency metrics with denominators;
4. attribution: Agent, Skill, task, tool, or environment;
5. accepted, rejected, unknown, and next cheapest experiment.

This skill does not implement business code, decide product priorities, or replace domain-specific review. It creates traceable coordination evidence for those Agents.
