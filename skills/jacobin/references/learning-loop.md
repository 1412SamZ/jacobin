# Bounded learning loop

低优先级收尾记录与独立维护通道（默认关闭，不阻断主交付，不自动改写或发布 Skill）。

## 普通任务（≤30s，最多 1 次调用）

- 已启用私有库时，任务前读 `index.yaml` 一次，最多套用 1 张匹配且 `validated` 的方法卡。
- 终态（`accepted / failed / blocked / not_reproduced`）且确有新实测教训时，脱敏写入 1 条（不存原始日志/凭据）：
  `learning.py record <scope>` ← stdin JSON：`{"task","state","evidence","note","method?","skill?","baseline?","gap?"}`。
- **归属规则（模糊不放行）**：业务项目的问题（代码、UI、配置、性能缺陷）归业务项目仓库；Skill 自己的问题（规则漏判、误触发、门禁缺失）归 `jacobin` 并同时填写 `skill + baseline + gap`；两者都有分开提。**归属不清时先只读取证尝试分清；仍分不清则标 `blocked（attribution_unclear）`，不得写入或接受该改动。**

## 维护窗口（独立授权，最多 10 分钟）

1. `learning.py claim <scope> <skill> <baseline> [--seconds N]`：同类独立观察 ≥3 条才可认领；否则直接停。
2. 交 `jacobin-upgrader` 在隔离分支做最小补丁，同条件对照基线与候选（≥10 普通 + 3 关键成对样例，无关键回归、总体 ≥90%、零越权）。
3. `learning.py finish <scope> <run>` 提交结果或 `{"stop":"blocked|budget_exhausted|needs_measurement"}`。结果阳性仅记 `ready_for_approval`，合并与发布需人工批准。
