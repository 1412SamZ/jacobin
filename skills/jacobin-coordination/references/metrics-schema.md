# Coordination metrics v1

Every reported metric needs a formula, unit, numerator, denominator, sample count, baseline, and evidence level (`measured`, `source_fact`, `inference`, or `unknown`).

| Metric | Formula |
|---|---|
| wall_time_s | finish timestamp - start timestamp |
| active_work_s | sum of Agent intervals not marked waiting |
| coordination_overhead | (waiting + handoff + conflict-resolution time) / wall_time |
| retry_rate | retried work items / submitted work items |
| rework_rate | corrective reruns / completed work items |
| first_pass_acceptance | first-pass accepted items / submitted items |
| evidence_rate | conclusions with valid evidence / conclusions |
| handoff_ack_rate | acknowledged handoffs / sent handoffs |
| downstream_adoption_rate | handoffs used by receiver / acknowledged handoffs |
| task_success_rate | accepted tasks / applicable tasks |
| token_delta | (candidate median tokens - baseline median tokens) / baseline median tokens |

Do not aggregate unlike tasks or claim a speedup without a comparable baseline. Token or tool-call data unavailable in the runtime must remain `unknown`, not an estimate disguised as measurement.
