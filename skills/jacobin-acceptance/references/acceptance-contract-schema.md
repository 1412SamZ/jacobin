# Acceptance contract schema

共享词汇表（按需填写，非必填全量）。

```yaml
contract:
  id: string
  version: integer
  objective: string
  scope: string
  non_goals: [string]
  constraints: [string]
  assumptions: [{ statement: string, status: confirmed|proposed|unknown, owner: string|null }]
  inferred_dimensions:
    - { id, name, source_span, reason, confidence: high|medium|low, missing_information: [], candidate_metrics: [], candidate_methods: [], status: inferred }
  acceptance_items:
    - id: string
      statement: string
      object: string
      kind: continuous|count|rate|binary|categorical|rubric|qualitative
      metric: { name, definition, unit, direct_or_proxy: direct|proxy|not_applicable }
      baseline: { value, reference, conditions }
      target: { rule, value, tolerance }
      measurement: { start_event, end_event, protocol, samples, warmup_or_exclusions, statistic_or_scoring, environment, tool }
      invariants: [string]
      evidence: [{ artifact, producer, location }]
      counterexample: string|null
      status: proposed|confirmed|blocked|verified|failed|not_applicable
  decision: { pass_rule, status: draft|confirmed|in_progress|passed|failed|unverified, confirmed_by, confirmed_at }
```

要点：`baseline` 对改进宣称必填；`p50/p95` 放 `statistic_or_scoring`，不可替代 `protocol`；`counterexample` 写出“指标过关但用户仍退回”的反例；`status` 区分提议与已确认。
