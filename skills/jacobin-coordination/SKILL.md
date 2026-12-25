---
name: jacobin-coordination
description: 多 Agent 协作时的职责与写入边界规则（单主责、互不冲突读写域、跨模型盲审交接）。队列、查重、状态流转、重试与事件日志统一交给 pipeline/orchestrator.py + SQLite，不再由 AI 手工维护 JSON 事件账本。
---

# Agent Coordination Boundary

单套状态机原则：**程序管状态，Skill 管边界**。
- 队列、查重、WIP 上限、`git worktree` 隔离、最多 2 轮打回、`events.jsonl` 日志，**全部归 [`pipeline/orchestrator.py`](../../pipeline/orchestrator.py) + SQLite**。
- 本 Skill 只管派工时的 3 条硬边界（仅在多 Agent 分工或用户明确要求协作时加载）：

## 1. 唯一主责与写入隔离
- 每个工作包只注册 1 个主责 Agent，明确：`agent_id | primary_skill | read_scope | write_scope | acceptance_owner`。
- 并行任务不得修改同一文件或写入域；单 Agent 兼多角时显式标记 `not_1_to_1`；用户要求单人完成时禁派任何子 Agent。
- 不适用的领域 Skill 必须输出 `not_applicable` 并停止。

## 2. 交接最小契约
- 上游交接必须带上：`task_identity`、范围/验收契约版本、`git diff` 或产物路径、验证输出及未测项（`unknown`）。
- 收到交接只代表接收，不代表通过；跨模型盲审只看 `role/skill card + diff + 门禁输出`，不传作者自白或思考过程。

## 3. 成本与停止线
- 默认串行 / 单 Worker；只有任务互不依赖且等待成本高于协调开销时才开 `run-batch --max-workers N`。
- 协调/等待耗时超过总耗时 25% 且质量未提升时，立即停止继续加 Agent。
- 缺分母或基线时，效率/提速一律记 `unknown`。
