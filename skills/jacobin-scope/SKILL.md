---
name: jacobin-scope
description: 评估需求真实范围与必要额外工作，明确非目标、依赖、主责、可行性检查与量化验收入口；不适用于简单只读问答。
---

# 任务范围与交付评估

只管“做什么、不做什么、谁负责、依赖什么”；指标定义与通过判定交给 [jacobin-acceptance](../jacobin-acceptance/SKILL.md)。区分事实、推断、假设、未知；额外工作只收必要项（`必须 / 应做 / 可选` + 不做后果）。

## 快速闭环

- **Fast Path**（单人、0→1/小而可逆、无不可逆/迁移/计费/安全密钥/外部发布、非仅出方案）：只填 [output-schema.md](references/output-schema.md) 的 `## 0` 一页契约，标 `jd_research: not_applicable (<理由>)`，最多 1 轮（≤3 问）阻塞澄清后直接进入授权实现。
- **标准评估**按顺序执行：
  1. **范围契约 + 可行性前置检查**：保留需求原文、目标、交付物、非目标、约束与时间边界。涉及平台/硬件/外部服务时先逐项核查工具链、权限、依赖、许可证与预算（`available / blocked / unknown`）。
  2. **方法偏差记录**：用户点名技术路线但实际偏离时，写清 `指定 → 实际 → 原因 → 是否改变验收`，不得偷换。
  3. **核心工作与领域不变量**：拆工作包、前置依赖与完成证据；从设备/状态机/并发幂等/离线重试/权限/时间金额口径/通知/兼容/保留中选适用项并写反例，不适用写理由。
  4. **双视角缺口扫描**：分别扫工程（架构、测试、稳定安全、发布回滚、监控文档）与产品（真实性、可用性、信任合规、留存/实验），参考 [role-catalog.md](references/role-catalog.md)。
  5. **JD 证据（默认跳过）**：单人/原型/职责固定/未要求对标时直接标 `jd_research: not_applicable (<理由>)`；仅定编招聘或跨职能上线评估时读 [jd-research.md](references/jd-research.md)。
  6. **验收与排期**：按 [measurement-playbook.md](../jacobin-acceptance/references/measurement-playbook.md) 补齐主结果指标、护栏、公式、单位、基线、阈值、样本与证据等级；有截止日期时列工时区间、可用产能、关键路径和最小砍除范围。
  7. **多 Agent 派工（按需）**：见 [multi-agent-protocol.md](references/multi-agent-protocol.md)；无编排权限只输出派工包并标“未执行”。

交付格式见 [output-schema.md](references/output-schema.md)，末尾单列“尚不能判定”项，不把计划当完成。
