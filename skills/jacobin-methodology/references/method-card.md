# 方法卡和改进日志

本文件是持久化模板。只填写有证据的字段；空缺用 `unknown`，不要猜测。建议每张卡一个稳定 ID，变更通过日志关联，不覆盖历史版本。

## 方法卡

```yaml
id: M-0001
title: "可区分的动作名称"
status: draft # draft | candidate | validated | retired
priority: medium # low | medium | high
scope:
  trigger: "何时启动"
  applies_to: ["任务/输入范围"]
  excludes: ["明确不适用的情况"]
contract:
  input: "需要什么证据或材料"
  steps: ["只写改变决策的步骤"]
  output: "可检查的产物"
  invariants: ["不能退化的质量/安全/兼容性"]
  stop_or_rollback: "何时停止、如何回到基线"
measurement:
  baseline: "版本、任务和测量条件"
  metrics:
    - name: "metric"
      formula: "numerator / denominator"
      unit: "unit"
      target: "target or unknown"
      sample: "n, window, scenario"
      evidence: "measured | source_fact | model | unknown"
evidence:
  observations: ["可回查的事实"]
  source_refs: ["任务、日志、实验或产物引用/哈希"]
  observation_events: ["O-0001"]
  counterexamples: ["已知反例"]
  confidence: low # low | medium | high
version: 0.1.0
last_reviewed: YYYY-MM-DD
```

## 改进日志

```yaml
id: I-0001
method_id: M-0001
from_version: 0.1.0
to_version: 0.2.0
proposal: "改了什么以及为什么"
lanes:
  quality: "发现 / 指标 / 风险 / 建议"
  efficiency: "发现 / 指标 / 风险 / 建议"
  transfer: "发现 / 指标 / 风险 / 建议"
quantification:
  baseline: "B"
  candidate: "C"
  ratio: "B/C or C/B with direction"
  100x_bound: "可达/不可达；公式和理由"
decision: accepted # proposed | accepted | rejected | needs_measurement
acceptance: "什么观察会接受或拒绝"
evidence: ["链接、日志、测试或明确的未知"]
rollback: "如何禁用并恢复 from_version"
recorded_at: YYYY-MM-DD
```

## 最小可读摘要

给人看的摘要只保留：`ID、适用范围、核心规则、一个质量指标、一个效率指标、最大风险、验证状态、版本`。公式、样本和反例放在卡片或实验附件中，避免每次复述长记录。
