# Candidate dimension inference schema

Use this schema before drafting a confirmed acceptance contract when a request contains an underspecified concept. It records useful hypotheses without converting them into user requirements.

```yaml
inferred_dimensions:
  - id: D-001
    name: "candidate outcome dimension"
    source_span: "exact phrase or context from the user"
    reason: "why this dimension is plausible"
    confidence: high | medium | low
    status: inferred
    missing_information:
      - "decision-changing unknown"
    candidate_metrics:
      - name: "metric candidate"
        definition: "what it would count or score"
        unit: "unit or null"
        direct_or_proxy: direct | proxy | unknown
    candidate_methods:
      - "measurement or evaluation approach"
    counterexample: "how this interpretation could be wrong"
```

Rules:

- `source_span` must point to user language or an explicit task fact; a model association is not evidence.
- `confidence` describes interpretation confidence, not delivery success.
- Candidate metrics and methods remain proposals until the user confirms them.
- A domain-specific dimension requires domain evidence or must be marked low-confidence.
- Do not silently reuse an example from a previous task as a default in a new task.
