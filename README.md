# Jacobin

Jacobin 是一套 Codex 工程协作 Skills。它先弄清这次要改什么，再定义做到什么算通过；遇到 Bug 时，先定复现方法和停止条件，再用证据判断是否修好。通常从 `$jacobin` 进入，按任务加载所需成员。

## 能做什么

| Skill | 职责 |
| --- | --- |
| [jacobin](skills/jacobin/SKILL.md) | 入口：按需求、缺陷或评估任务选择流程，衔接范围、实现和验证。 |
| [jacobin-scope](skills/jacobin-scope/SKILL.md) | 澄清新增或修改需求，划定范围、非目标、依赖和负责人。 |
| [jacobin-acceptance](skills/jacobin-acceptance/SKILL.md) | 把「好用」「稳定」等目标变成可测量的标准，明确样本、阈值和证据。 |
| [jacobin-defect](skills/jacobin-defect/SKILL.md) | 区分发生频次与复现率，设复现预算、核实根因、审计最小修复、验证回归并记录结果。 |
| [jacobin-coordination](skills/jacobin-coordination/SKILL.md) | 有派工需求且工具可用时，明确 Agent 职责、读写范围、交接与回传证据。 |
| [jacobin-methodology](skills/jacobin-methodology/SKILL.md) | 复盘流程，评审、版本化和沉淀可复用方法。 |
| [jacobin-upgrader](skills/jacobin-upgrader/SKILL.md) | 用基线、可比样例和回归门槛评估 Skill 的变更。 |
| [jacobin-review](skills/jacobin-review/SKILL.md) | 仅审查 Android Automotive 显示链路，不是通用代码审查。 |

Jacobin 负责组织流程，写代码和跑测试由获授权的 Codex Agent 完成。无派工工具时可以由主 Agent 完成，不强制多 Agent。Bug 耗尽预算仍未复现时，只报告未复现或阻塞，不宣称修好；把初版修复 diff 尽量缩到约 1/10 是优化目标，不是验收门槛。

## 最近更新

- **复盘分层**：区分执行事实、Skill 规则问题和可迁移原则。提炼原则时写清根据、适用边界和反例。
- **范围前置检查**：切换平台、设备或外部依赖时，先核查可行性。用户指定技术路线时，保留偏差原因和确认状态。
- **验收分层**：区分产物、目标环境运行和用户任务；适用的关键证据不齐时，不把整体写成通过。内容删改还要核查语义不变量。
- **交接闭环**：分派、产物就绪、回执、验证各有状态，收到不等于验收通过。需求中的例子和明确范围也要分开，见[候选方法卡](skills/jacobin-methodology/references/example-scope.md)。

## 在 Codex 中使用

把 [`skills/`](skills/) 下的 **8 个目录**一同复制到 Codex 使用的 Skills 目录，保持它们并列。通常是 `~/.codex/skills`；如果设置了 `CODEX_HOME`，则是 `$CODEX_HOME/skills`。不要只复制入口，也不要直接覆盖已有同名版本，先对比本地改动。然后打开新的 Codex 会话，输入 `$jacobin`。

在没有同名 Skills 的环境里，可以从本仓库根目录运行以下 Bash 命令。发现已有同名目录时会停止：

```bash
(
  set -eu
  jacobin_skills_dest="${CODEX_HOME:-$HOME/.codex}/skills"
  for jacobin_skill_dir in skills/jacobin skills/jacobin-*; do
    jacobin_skill_dest="$jacobin_skills_dest/${jacobin_skill_dir##*/}"
    if [ -e "$jacobin_skill_dest" ] || [ -L "$jacobin_skill_dest" ]; then
      printf '已有同名目录，未安装：%s\n' "$jacobin_skill_dest" >&2
      exit 1
    fi
  done
  mkdir -p -- "$jacobin_skills_dest"
  cp -R -- skills/jacobin skills/jacobin-* "$jacobin_skills_dest/"
)
```

可以直接这样提需求：

```text
$jacobin 新增 PNG 导出。先拆范围和验收标准，再实现。
$jacobin 把“提交”改成“发送”，原行为不变，只给验收方案。
$jacobin 修这个 Bug：点击发送时偶尔提示成功，但对端没收到。先定复现预算和验证方法。
$jacobin 只诊断这个回归，不改代码。预算到了仍未复现就汇报。
```

核心流程由 Codex 读取各 Skill 的 Markdown 说明。可选辅助脚本使用 Python 3；方法库校验额外需要 PyYAML，Android 显示审查的预筛脚本需要 Git。

## 让经验在下次任务里有用

可以在一次任务开始时要求「验收完成或明确阻塞后做短复盘」，也可以在项目的 `AGENTS.md` 把它设为长期收尾规则。当前没有后台任务自动触发，每次只调用 `$jacobin` 并不保证复盘、持久化或自改 Skill。

```text
$jacobin 做完这个任务后做短复盘：事实和验收证据是什么，哪里发生了返工，哪条原则能复用、何时不适用。最多提一个 Skill 改进候选；不改 Skill，不发布。
```

1. 用 [jacobin-methodology](skills/jacobin-methodology/SKILL.md) 从每次复盘提炼候选方法。需要跨会话记忆时，明确授权一个本地 `.methodology/` 位置，只存脱敏事实、证据索引、方法版本和适用边界。没有新发现就不建卡。
2. 下一次任务开始时，按触发条件、适用范围和例外查已验证的方法，记录实际使用的版本。候选方法先拿可比任务和反例测试；一次成功不算验证。
3. 同类问题反复出现、且证据指向 Skill 规则时，再用 [jacobin-upgrader](skills/jacobin-upgrader/SKILL.md) 确认要改哪些 Skill。冻结旧版和用例，让新旧版做同一批任务，比较验收通过率、误报通过、返工、耗时和 token。缺测就标未知，不改当前版本；通过后才按授权更新，并保留回退点。GitHub 发布另需授权。
