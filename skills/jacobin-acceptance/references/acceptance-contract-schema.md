# Acceptance contract schema

Use this as a shared vocabulary between the acceptance skill, domain skills, an eventual app, and verification tooling. It is a conceptual schema, not a requirement that every field be filled for every task.

```yaml
contract:
  id: string
  version: integer
  objective: string
  scope: string
  non_goals:
    - string
  constraints:
    - string
  assumptions:
    - statement: string
      status: confirmed | proposed | unknown
      owner: string|null

  inferred_dimensions:
    - id: string
      name: string
      source_span: string
      reason: string
      confidence: high | medium | low
      missing_information:
        - string
      candidate_metrics:
        - name: string
          definition: string
          unit: string|null
          direct_or_proxy: direct | proxy | unknown
      candidate_methods:
        - string
      status: inferred

  acceptance_items:
    - id: string
      statement: string
      object: string
      kind: continuous | count | rate | binary | categorical | rubric | qualitative
      metric:
        name: string|null
        definition: string
        unit: string|null
        direct_or_proxy: direct | proxy | not_applicable
      baseline:
        value: number|string|null
        reference: string|null
        conditions: string|null
      target:
        rule: string
        value: number|string|null
        tolerance: string|null
      measurement:
        start_event: string|null
        end_event: string|null
        protocol: string
        samples: string|null
        warmup_or_exclusions: string|null
        statistic_or_scoring: string|null
        environment: string|null
        tool: string|null
      invariants:
        - string
      evidence:
        - artifact: string
          producer: string|null
          location: string|null
      counterexample: string|null
      status: proposed | confirmed | blocked | verified | failed | not_applicable
      notes: string|null

  decision:
    pass_rule: string
    status: draft | confirmed | in_progress | passed | failed | unverified
    confirmed_by: string|null
    confirmed_at: string|null
```

## Field semantics

- `objective` is the outcome, not the implementation plan.
- `scope` and `non_goals` prevent an agent from quietly expanding the task.
- `kind` allows non-numeric criteria when a number would be misleading.
- `metric.definition` says exactly what is counted or scored. A metric name alone is not enough.
- `baseline` is required for improvement claims unless the user explicitly accepts an absolute target without comparison.
- `measurement` is the reproducible protocol. `p50` and `p95` belong in `statistic_or_scoring`; they do not replace the protocol.
- `invariants` capture things that must not worsen while another metric improves.
- `counterexample` records a way the metric could pass while the user would still reject the result.
- `status` prevents proposed values from being mistaken for user-approved requirements.

## Example: performance optimization

```yaml
contract:
  objective: Reduce color-adjustment response latency without changing rendered colors.
  scope: Color adjustment path on the selected device and build.
  acceptance_items:
    - id: latency
      statement: Input-to-display p95 latency is at or below the confirmed target.
      object: Color adjustment interaction
      kind: continuous
      metric:
        name: input_to_present_latency
        definition: Time from the input event entering the adjustment callback until the resulting frame is presented.
        unit: ms
        direct_or_proxy: direct
      baseline:
        value: null
        reference: Same scenario measured before the change.
      target:
        rule: "<="
        value: null
        tolerance: To be confirmed by the user.
      measurement:
        start_event: Input event enters the adjustment callback.
        end_event: Resulting frame is actually presented to the display.
        protocol: Warm up, then replay the same adjustment sequence under fixed conditions.
        samples: To be confirmed; record raw timestamps for every sample.
        statistic_or_scoring: p50 and p95 using a stated percentile convention.
        environment: Selected device, OS, build, refresh rate, and color input set.
      invariants:
        - Rendered color output is unchanged within the confirmed tolerance.
        - Dropped-frame rate does not increase.
      evidence:
        - artifact: Before/after raw timings and performance trace.
      counterexample: A faster function return that still leaves the displayed frame late.
      status: proposed
```
