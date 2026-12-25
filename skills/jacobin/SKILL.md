---
name: jacobin
description: "协调工程交付：澄清范围、定义可量化验收、按预算诊断 Bug 与回归、按需派工和跨模型审查；不直接写业务代码。"
---

# Jacobin

Jacobin 是工程协作入口，不亲自实现业务功能。只按需加载成员（见 [bundle-manifest.yaml](references/bundle-manifest.yaml)）：

| 成员 | 职责 |
| --- | --- |
| `jacobin-scope` | 范围、非目标、依赖、工作包、主责 |
| `jacobin-acceptance` | 维度、指标、口径、证据分级与通过规则 |
| `jacobin-defect` | Bug 复现预算、根因证据、最小修复审计 |
| `jacobin-coordination` | 多 Agent 唯一主责与写入隔离（状态机归 `pipeline/orchestrator.py`） |
| `jacobin-methodology` | 复盘与方法卡沉淀 |
| `jacobin-upgrader` | 基线对照与回归门禁升级 Skill |

可选领域包（如 `packs/android-automotive/jacobin-review`）仅在命中对应领域时加载；否则输出 `not_applicable` 并停止。

## 路由

- **普通需求**：`jacobin-scope` → `jacobin-acceptance` → 授权实现/验证 → 汇报。
- **Fast Path（单人 / 0→1 / 小而可逆 / 非 Bug / 无不可逆或安全密钥或外部发布）**：一页契约（目标、非目标、可行性前置检查、方法偏差如有、三层验收与 `assumed` 项，标 `jd_research: not_applicable`）→ 最多 1 轮（≤3 问）阻塞澄清 → 直接实现并分层验收。**绝不跳过**可行性检查、方法偏差记录、`proxy` 口径和 `artifact_verified / runtime_verified / user_verified` 分层。
- **Bug / 回归 / 偶现**：`jacobin-scope` → `jacobin-defect`（冻结复现预算与停止线）→ `jacobin-acceptance` → 授权修复 → 缺陷与回归验收。未复现记 `not_reproduced`，阻塞记 `blocked`，均不等同于修复；Diff 缩减 10× 只是优化目标，不是放行门槛。

## 派工与铁律

1. **单人指令优先**：用户要求“单 Agent / 不用子 Agent”时零子 Agent 执行。否则按 `jacobin-scope` 的边界决定是否派工；只在汇报中计数**实际成功创建/复用**的子 Agent。
2. **保留原文与范围**：引用当前需求原文，不把示例或上轮任务当目标（参考 [example-scope.md](../jacobin-methodology/references/example-scope.md)）。
3. **证据优先**：缺基线、分母或运行证据时严禁称 `passed` / `validated` / `improved`，老实标 `unknown`。
4. **问题归属分流（模糊不放行）**：业务代码/UI/性能/配置缺陷 → 只提给**业务项目仓库**；Skill 规则漏判、误触发、门禁缺失或过拟合 → 只提给 **`jacobin` 仓库**；两者都有时拆开分别提，不混进同一个 PR。**归属不清时先做最小只读取证尝试分清（对照报错/diff 与 Skill 原文）；仍分不清必须标 `blocked（attribution_unclear）`，不得模糊处理或接受该改动。**
5. **交付清单**：当前需求与解释、启用/不适用的成员、范围与验收产物、验证层级证据、未决 `unknown`、下一次最省成本检查及最终结论（`accepted / conditional / failed / blocked`）。

## 旁路学习与复盘（按需加载）

- 学习闭环（默认关闭、单次 ≤30s）：见 [learning-loop.md](references/learning-loop.md)。
- 复盘抽象分层（`execution_review / skill_review / transferable_abstraction`）：见 [reflection-levels.md](references/reflection-levels.md)。
