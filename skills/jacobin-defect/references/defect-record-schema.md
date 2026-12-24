# 缺陷记录模板

按同一 ID 追加证据，变更契约时递增版本并保留原判据。以下 YAML 是未测起点：`unknown` 表示未知，0 仅表示已计数的零，空列表表示还没有条目。用脱敏摘录或稳定引用代替敏感数据。每次只更新变化项，不重复粘贴整份记录。

```yaml
defect_id: "DEF-YYYYMMDD-..."
revision: 1
request:
  task_identity: unknown
  verbatim_or_ref: unknown
  source: unknown
  authorized_action: unknown
  privacy_limits: unknown
description:
  actual: unknown
  expected: unknown
  impact: unknown
  first_seen: unknown
  last_seen: unknown
frequency:
  numerator: unknown
  denominator: unknown
  unit: occurrences_per_eligible_operation
  window: unknown
  population: unknown
  source: unknown
  value: unknown
  evidence: unknown
environment:
  version_or_commit: unknown
  platform_device: unknown
  configuration: unknown
  inputs_and_preconditions: unknown
reproduction:
  status: reported
  steps: []
  start_event: unknown
  end_event: unknown
  sample_unit: unknown
  exclusions: unknown
  hit_rule: unknown
  miss_rule: unknown
  measurement: unknown
  evidence_location: unknown
  expected_probability: unknown
  target_detection_probability: unknown
  assumptions_and_source: unknown
  target_valid_samples: unknown
  valid_samples: 0
  invalid_attempts: 0
  hits: 0
  rate: unknown
budget:
  basis: unknown
  limit: {attempts: unknown, strategies: unknown, minutes: unknown, tokens: unknown, calls: unknown}
  used: {attempts: 0, strategies: 0, minutes: 0, tokens: unknown, calls: 0}
  stop_reason: unknown
attempts: []
root_cause:
  status: root_cause_unconfirmed
  conclusion: unknown
  evidence: []
  confidence: unknown
patch:
  status: unknown
  baseline_ref: unknown
  files: []
  diff_before: {files: unknown, added: unknown, removed: unknown}
  diff_after: {files: unknown, added: unknown, removed: unknown}
  reduction_ratio: unknown
  minimization_decision: unknown
  relevant_changes: []
  unrelated_changes: unknown
  test_changes: unknown
  new_dependencies: unknown
  dependency_audit: unknown
  rollback: unknown
verification:
  contract_id_version: unknown
  contract_status: draft
  status: needs_measurement
  direct_test: []
  regression_tests: []
  new_issue_guardrails: []
  evidence_coverage: {valid: 0, required: unknown, ratio: unknown}
  residual_unknowns: []
record:
  fix_method: unknown
  verification_method: unknown
  reason_unfixed: unknown
  introduced_issue_and_cause: unknown
  next_check: unknown
  persisted_at: not_persisted
```

## 追加记录

- `attempts` 每项写 `id/范围、策略、输入或契约版本、发起数、有效数、命中数、无效原因、耗时、证据引用、是否有用及原因`。同结果可合并，保留编号。有效/无效样本与方法是否有用是两回事；未命中也可能排除假设。
- `verification` 三组逐项写 `契约项 ID、基线、阈值、条件、样本/分母、实测、证据、状态`。复用验收契约引用，必需项不得漏记。若长测未结束，另记已完成/计划、预计剩余时间和下次反馈点。
- `dependency_audit` 无新增时注明不适用；有新增时记必要性、直接/传递关系、版本、锁文件、兼容性、许可证、安全/体积影响、批准凭据与回滚方式。
- 未修复写原因；新问题写修前/修后差异、引入的改动或假设、因果证据与未确认部分。没有发现时限定检查范围。记录位置只用已授权渠道。

## 一致性检查

- 实测频次与复现率分开；无有效分母时为 `unknown`。发起数 = 有效数 + 无效数，命中数 ≤ 有效数；未结束的操作单列。复现率 = 命中数 / 有效数。目标 N 只用于诊断，不能替代验收样本。
- 复现状态：`reported → reproduction_plan → reproduced | not_reproduced | blocked`；单列根因状态 `root_cause_confirmed | root_cause_unconfirmed`、修复状态 `patch_candidate` 或未修原因。停止后保留原结果，不能把没复现改成已修。
- 验收状态为 `needs_measurement | blocked | failed | accepted`。单项按验收契约标记 `verified | failed | blocked | not_applicable`。证据覆盖率 = 有有效证据的必需项 / 全部必需项；分母须大于 0，覆盖率 100% 且全部达标才可能 `accepted`。记录缺失、证据缺失或回归失败不能通过。
- 10× 是优化目标，不是通过条件。比较同一基线的两版有效代码增删行，测试单列。
