# Measurement playbook

Use the smallest protocol that can support the decision. Always state the observation boundary, conditions, sample scope, calculation, and evidence.

## General protocol

1. State the decision the measurement will support.
2. Choose a direct measure when possible; label a proxy and its limitation.
3. Define the start and end events or the scoring rubric before collecting data.
4. Fix the inputs and environment enough for before/after comparison.
5. Define warm-up, exclusions, sample count, and aggregation in advance.
6. Save raw observations or inspectable artifacts, not only a summary number.
7. Compare the result to the confirmed target and guardrails.

## Latency and throughput

For a latency claim, define the user-visible or system-relevant boundary. “Function returned” and “frame displayed” are different endpoints. Record each observation in the same units, include warm-up and outlier rules, and state the percentile convention. p50 and p95 summarize a sample; they do not specify how the sample was obtained.

For throughput, define the work unit, concurrency, duration, warm-up, and whether errors or retries count as successful work. Report both throughput and failure/quality guardrails when a higher rate can hide degraded results.

## Correctness and functionality

Use a representative test set and an explicit oracle: expected output, invariant, state transition, or acceptance checklist. Include boundary cases that could pass a happy-path test while violating the real goal. Evidence may be automated test results, captured outputs, logs, or a reproducible manual procedure.

## Reliability

Define workload, observation window, failure event, retry policy, and denominator. A claim such as “stable” needs a rate, count, or time-based rule and the conditions under which it was observed.

## Content, visual, and subjective quality

Use a reference set, anchored rubric, or pairwise comparison. Define who or what evaluates it, the rating anchors, the minimum acceptable level, and the critical defects that fail regardless of average score. Do not replace a missing definition with an unqualified “looks good.”

## Optimization

Measure a baseline before changing the implementation. Re-run the same scenario after the change with the same measurement boundaries. Report absolute values and relative change, plus invariants such as correctness, visual output, resource limits, or error rate. If the test conditions changed, do not present the comparison as causal without explaining the difference.
