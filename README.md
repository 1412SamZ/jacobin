# Jacobin

Jacobin 是一套给 AI 编程助手用的工程协作规则（Skills）。它主要管三件事。

- 干活前先弄清楚要改什么，别一上来盲写。
- 做完拿证据说话，把编译通过、模拟器或测试跑通、真机和用户实测分开汇报，没测的地方老实写 `unknown`。
- 修 Bug 时先定复现方法和停止条件，复现不了就汇报，不瞎猜也不硬说修好了。

## 快速安装（Codex）

把 [`skills/`](skills/) 下的 **7 个核心目录**一起复制到你的 Skills 目录（默认 `~/.codex/skills`，设置了 `CODEX_HOME` 则是 `$CODEX_HOME/skills`）。不要覆盖本地改过的同名目录。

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

开一个新会话，用 `$jacobin` 起头直接提需求就行。

```text
$jacobin 做个小原型，先确认关键限制再直接写代码。
$jacobin 把“提交”改成“发送”，其他行为不变，只给验收方案。
$jacobin 修这个 Bug，点击发送偶尔提示成功但对端没收到。先定复现预算。
$jacobin 只排查这个回归，不改代码，到了预算还没复现就停下来汇报。
```

## 7 个核心成员分别干什么

| 目录 | 一句话作用 |
| --- | --- |
| [jacobin](skills/jacobin/SKILL.md) | 入口，判断走哪种流程，单人小原型直接走快路径 |
| [jacobin-scope](skills/jacobin-scope/SKILL.md) | 划清做什么、不做什么、依赖和负责人 |
| [jacobin-acceptance](skills/jacobin-acceptance/SKILL.md) | 把“好用”“稳定”“省电”拆成能测的标准和证据 |
| [jacobin-defect](skills/jacobin-defect/SKILL.md) | 修 Bug 专用，管复现次数、根因证据和回归验收 |
| [jacobin-coordination](skills/jacobin-coordination/SKILL.md) | 多个 AI 协作时明确各自读写范围和交接格式 |
| [jacobin-methodology](skills/jacobin-methodology/SKILL.md) | 复盘流程，沉淀可以复用的做法 |
| [jacobin-upgrader](skills/jacobin-upgrader/SKILL.md) | 拿基线和对照样例评估 Skill 改得好不好 |

如果只是普通项目开发，不用管下面两个可选部分。

- **可选领域包** [jacobin-review](packs/android-automotive/jacobin-review/SKILL.md)（Android Automotive 车机显示审查）和 [jacobin-connectivity-review](packs/connectivity/jacobin-connectivity-review/SKILL.md)（多设备互联通信审查与实测坑沉淀），均不在默认核心包内，按项目需要单独复制即可。
- **可选自动化流水线** [pipeline/README.md](pipeline/README.md) 用外层 Python 和 SQLite 管任务队列、`git worktree` 独立目录、跨模型盲审和自动检查，不再全靠 AI 自己记进度。运行静态门禁和护栏检查直接执行 `python3 -B scripts/check_skills.py`。

## 这版改了什么（相对于旧版 8 个默认包）

- **单人小原型更快动手**。满足小改动、可逆、无高风险上线条件时，走一页精简 Fast Path，不再反复改好几版大表格，也不会默认去搜招聘 JD。
- **省上下文（v0.6 瘦身）**。默认核心 `skills/{jacobin,jacobin-scope,jacobin-acceptance}` 从 `866L / 68,359B` 压到 **`381L / 27,993B`**（减少 59%），`DEFAULT_MAX_CORE_MD_BYTES` 收紧到 `35,000B`；`jacobin-coordination` 已移除手工 JSON 事件账本与 `record_event.py`，状态机统一归 `pipeline/orchestrator.py` + SQLite。
- **跨项目自动流水线（默认 `antigravity` Worker + `codex` Reviewer，可选 `claude / kimi / glm / deepseek` 自动跳过缺失项）**。支持 `--worker-card` / `--reviewer-card` 审任意业务项目、独立 `review-diff`、可选 `run-batch --max-workers N`、以及默认 `--dry-run` 的 **`poll-gh` + 可选 `--open-draft-pr`**（只开 Draft PR，绝不自动合并）。`codex_reviewer.sh` 已用本机只读 `codex` 真跑通。
- **安全提单助手**。默认还是由仓库拥有者在 GitHub 自己提 Issue；[`pipeline/report_issue.py`](pipeline/report_issue.py) 只在你想整理脱敏草稿时用，默认 `--dry-run` 不联网。

## 进阶说明（平时不用开）

如果要跨会话记经验，可以手动初始化一个私有本地库（默认不开启，不启动后台服务，不写入当前仓库）。

```bash
(
  set -eu
  umask 077
  jacobin_learning_root="${CODEX_HOME:-$HOME/.codex}/jacobin-learning"
  python3 skills/jacobin-methodology/scripts/init_library.py "$jacobin_learning_root"
  python3 skills/jacobin/scripts/learning.py --library "$jacobin_learning_root/.methodology" enable
)
```

普通任务结束最多花 30 秒记一条脱敏观察，凑够 3 个独立可比样本才排队做改进。具体停止规则和对照门槛见 [学习闭环说明](skills/jacobin/references/learning-loop.md)。方法库校验脚本另外需要 PyYAML，车机预筛脚本需要 Git，其余核心流程只用 Python 3 标准库和 Markdown。
