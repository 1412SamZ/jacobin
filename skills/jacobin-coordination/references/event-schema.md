# Agent event schema v1

The schema is intentionally small. Unknown fields may be added under `extensions`, but required fields must remain present.

```yaml
schema: agent-event/v1
event_id: evt-unique-id
run_id: run-id
task_id: task-id
task_identity: "short immutable description of the current user request"
sender: agent-id
receiver: agent-id-or-coordinator
event_type: task.assigned
created_at: RFC3339 timestamp
status: ready|accepted|rejected|blocked|failed|superseded|not_applicable
facts:
  - id: F-1
    statement: observable fact
    evidence: path-or-command-or-user-input
    confidence: high|medium|low
source_request:
  text: "current user request or stable reference"
  sha256: optional
input_artifact_versions: []
target_consumer: agent-id-or-user
assumptions:
  - id: A-1
    statement: assumption
    owner: agent-id
    expiry: task-end|timestamp|decision-id
inferences:
  - id: I-1
    statement: derived conclusion
    basis: F-1
    confidence: high|medium|low
artifacts:
  - path: relative/path
    kind: contract|code|test|finding|report
    version: string
    sha256: optional
acceptance:
  - id: AC-1
    check: executable or inspectable condition
    command: optional command
    expected: result
risks:
  - id: R-1
    severity: S0|S1|S2|S3
    statement: risk
    owner: agent-id
blockers: []
next_action:
  owner: agent-id
  action: concrete action
  due: optional timestamp
```

For `handoff.acknowledged`, include `ack_for` with the original `event_id` and `ack_status` as `accepted`, `rejected`, or `blocked`.

For `inference.proposed`, include candidate dimensions with source spans and confidence. For `clarification.requested`, include only questions that can change scope or acceptance.
