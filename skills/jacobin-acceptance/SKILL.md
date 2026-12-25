---
name: jacobin-acceptance
description: 将模糊目标转化为用户确认、可量化、可复现的验收契约（指标、口径、基线、证据与通过/失败规则）。
---

# Quantified Acceptance

只管“做到什么算完成、怎么测、需要什么证据”；范围与排期归 `jacobin-scope`。

## 三层验收门槛（`overall` 取最低层）

```text
artifact_verified   源码、单测、构建或静态契约已验证
runtime_verified    目标设备、真实部署或集成链路已运行
user_verified       用户核心任务在约定场景中完成
```

- 缺关键运行证据时只能是 `conditional` / `unverified`，严禁拿低层或 `proxy`（代理指标）冒充高层 `passed`。
- 所有数字与假设显式标状态：`confirmed / proposed / assumed / unknown / not_applicable`。
- 优化或删除/合并逻辑时必须列**不变量**与**反例**（如：指标过关但用户仍会退回的情况）；关键事实错误 > 0 直接失败。
- 偏离用户指定方法时，必须写清偏差、原因、是否确认，以及验收的是结果还是指定方法。

## 模糊目标拆解与流程

1. **解析原文**：保留用户原话，区分用户事实与推断。遇到“稳定/快/好用”等形容词，先按 [inference-schema.md](references/inference-schema.md) 给候选维度、指标与测量法（均标 `inferred / proposed`），最多追问 **≤3 个**会改变裁决的关键问题。
2. **起草契约**：按 [acceptance-contract-schema.md](references/acceptance-contract-schema.md) 写清对象、口径/单位、基线、阈值、起止事件、样本与工具（参考 [measurement-playbook.md](references/measurement-playbook.md)）。**`p50/p95` 是统计量，不是测量方法**。
3. **冻结再改**：改进类任务改前先测同口径基线；诊断类必须配复现/trace/测试才许宣称根因。小且可逆且目标已明确时直接写清条件执行，不做仪式化审批。
4. **收尾对照**：逐条列 `规则 | 实测值与单位 | 条件与样本 | 证据位置 | pass/fail/unverified | 剩余不确定与最便宜下一步`。
