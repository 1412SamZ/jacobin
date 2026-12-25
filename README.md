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

可选扩展包（不计入默认通用核心）：

- [jacobin-review](packs/android-automotive/jacobin-review/SKILL.md)：仅审查 Android Automotive 显示链路，不是通用代码审查。

Jacobin 负责组织流程，写代码和跑测试由获授权的 Codex Agent 完成。无派工工具时可以由主 Agent 完成，不强制多 Agent。Bug 耗尽预算仍未复现时，只报告未复现或阻塞，不宣称修好；把初版修复 diff 尽量缩到约 1/10 是优化目标，不是验收门槛。

## 最近更新

- **复盘分层**：区分执行事实、Skill 规则问题和可迁移原则。提炼原则时写清根据、适用边界和反例。
- **范围前置检查**：切换平台、设备或外部依赖时，先核查可行性。用户指定技术路线时，保留偏差原因和确认状态。
- **验收分层**：区分产物、目标环境运行和用户任务；适用的关键证据不齐时，不把整体写成通过。内容删改还要核查语义不变量。
- **交接闭环**：分派、产物就绪、回执、验证各有状态，收到不等于验收通过。需求中的例子和明确范围也要分开，见[候选方法卡](skills/jacobin-methodology/references/example-scope.md)。

## 在 Codex 中使用

把 [`skills/`](skills/) 下的 **7 个核心目录**一同复制到 Codex 使用的 Skills 目录，保持它们并列。通常是 `~/.codex/skills`；如果设置了 `CODEX_HOME`，则是 `$CODEX_HOME/skills`。仅在做 Android Automotive 显示审查时额外复制 [`packs/android-automotive/jacobin-review`](packs/android-automotive/jacobin-review/)。不要只复制入口，也不要直接覆盖已有同名版本，先对比本地改动。然后打开新的 Codex 会话，输入 `$jacobin`。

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

普通 `$jacobin` 工程任务先交付，再做一次低优先级检查。**最多 30 秒、1 条记录，不另开测试或派工。** 没有新证据、任务未结束、用户要求跳过或到时，就直接收尾。下一次任务会优先查已授权的方法库，只复用适用且已验证的方法。

要保留跨会话经验，可从本仓库根目录运行一次以下命令。它仅初始化一个私有本地库，不启动后台服务、不把使用记录写入仓库。已有库时，不要再初始化；用 `--library` 指定那个已授权且权限受限的目录。

```bash
(
  set -eu
  umask 077
  jacobin_learning_root="${CODEX_HOME:-$HOME/.codex}/jacobin-learning"
  python3 skills/jacobin-methodology/scripts/init_library.py "$jacobin_learning_root"
  python3 skills/jacobin/scripts/learning.py --library "$jacobin_learning_root/.methodology" enable
)
```

只有同一个 Skill 的同一问题有 **3 个独立、可比且有证据的任务**，才排队做改进。需维护时，可发「`$jacobin` 运行一次低优先级维护轮次：只评估已授权范围内的一个候选，不替换、不发布」，确认维护范围、目标 Skill 和当前基线。已经配置外层调度的环境也可在维护窗口触发此请求；安装 Skill 本身不会启动调度。

每个维护窗口最多 **1 个候选、10 分钟**，用同一批用例对照新旧版。无新证据不重跑；关键失败、缺失指标或超时就停。测试达标只标为待批准，保留回退点，不自动替换正在用的 Skill，也不推 GitHub。详见[学习闭环和停止规则](skills/jacobin/references/learning-loop.md)。
