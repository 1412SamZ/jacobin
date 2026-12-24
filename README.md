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
