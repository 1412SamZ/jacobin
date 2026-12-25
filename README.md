# Jacobin

Jacobin 是一套给 AI 编程助手用的工程协作规则（Skills）加可选的确定性调度流水线，核心原则只有一句：

> **能确定的全交给脚本（状态、去重、重试、门禁、脱敏、阈值触发）；AI 只干需要判断力的事（拆需求、写代码、独立盲审挑刺）。**

## 整体流程框架

```mermaid
flowchart TD
    A["用户 / GitHub Issue (带标签)"] --> B["pipeline/orchestrator.py + SQLite\n队列 / 查重 / WIP 上限 / git worktree 隔离"]
    B --> C["Worker (单 Agent 按需加载 Skill)\n默认 antigravity (agy → gemini) | 可选 codex"]
    C --> D["G1 确定性门禁\nscripts/check_skills.py 或项目 --g1-cmd-json"]
    D -- 失败 --> X["blocked (不烧盲审 Token)"]
    D -- 通过 --> E["只读跨模型盲审 Reviewer\n跳过同模型 | codex → claude → kimi → glm → deepseek"]
    E -- "REQUEST_CHANGES (最多打回 2 次)" --> C
    E -- "第 3 轮仍未过" --> X
    E -- APPROVE --> F["可选 G2 行为门禁 (默认 needs_measurement)"]
    F --> G["输出本地 .patch 或 --open-draft-pr\n(绝不自动合并，等你人工 Merge)"]
    G --> H["retro-check (纯 SQL 门槛检查，0 AI 成本)\nmerged=正样本 | closed=负样本 | open=忽略"]
    H -- "同类语义 gap < 3 且未满批次" --> I["静默退出 (0 Token)"]
    H -- "达标 (生成脱敏快照)" --> J["按需唤醒 jacobin-methodology\n提炼候选方法卡 / 经验"]
    J --> K["jacobin-upgrader 对照验证\n人工批准后才合入"]
```

### 先把几个容易混的概念说清楚

- **7 个核心 Skill ≠ 7 个常驻 Agent**：Skill 是**检查手册**，同一个 Worker 按阶段翻页即可；只在 **跨模型防自审盲审**、**互不冲突的任务并行（`run-batch --max-workers N`）**、或 **重度只读调研隔离上下文** 时才拆多 Agent。
- **Reviewer 不改代码**：盲审是只读的，只输出 `APPROVE` / `REQUEST_CHANGES`（最多 5 条 `file:line | 问题 | 反例 | 最小修复`）和可选的 `gap=<短病名> | owner=business|skill|unclear`。**改代码的始终是 Worker。**
- **发 PR 之前打回重改，发 PR 之后人工接管**：本地闭环内 `REQUEST_CHANGES` 会喂回 Worker 重改（最多打回 2 次，共 3 轮）；Draft PR 发到 GitHub 后停在人工审阅合并，不自动监听 PR 评论，也不自动合并。
- **问题归属分明（模糊不放行）**：业务代码/UI/配置/性能缺陷 → 归业务仓库；Skill 规则漏判/误触发/门禁缺失 → 归 `jacobin`；分不清先取证，仍不清则标 `blocked（attribution_unclear）`。
- **成本诚实记账**：`wall_ms` 由脚本实测；`tokens_in` / `tokens_out` 仅在 API/CLI 返回真实账单时通过 `JACOBIN_USAGE_FILE` 写入，拿不到老实记 `unknown`（`NULL`），绝不用字数冒充。

## 7 个核心 Skill + 2 个扩展包

| 目录 | 分类 | 一句话作用 |
| --- | --- | --- |
| [jacobin](skills/jacobin/SKILL.md) | 日常 | 入口；单人小原型直接走精简 Fast Path |
| [jacobin-scope](skills/jacobin-scope/SKILL.md) | 日常 | 划清做什么、不做什么、依赖和负责人 |
| [jacobin-acceptance](skills/jacobin-acceptance/SKILL.md) | 日常 | 把“好用/稳定/省电”拆成可测指标与三层证据 |
| [jacobin-defect](skills/jacobin-defect/SKILL.md) | 日常 | 修 Bug 先定复现预算与停止线，未复现不得喊修好 |
| [jacobin-coordination](skills/jacobin-coordination/SKILL.md) | 协作 | 多 Agent 分工时的写入隔离、盲审交接与 25% 停止线 |
| [jacobin-methodology](skills/jacobin-methodology/SKILL.md) | 复盘 | 只观察评审、沉淀方法卡，不直接改业务代码 |
| [jacobin-upgrader](skills/jacobin-upgrader/SKILL.md) | 迭代 | 拿基线与成对样例验证 Skill 改动是否真变好 |

**可选扩展包**（不占核心体积预算，按项目需要单独挂载）：
- [jacobin-review](packs/android-automotive/jacobin-review/SKILL.md)：Android Automotive 车机显示链路审查。
- [jacobin-connectivity-review](packs/connectivity/jacobin-connectivity-review/SKILL.md)：多设备互联通信（USB / LAN / TLS / 重连）审查与实测坑沉淀。

## 快速安装（核心 7 个 Skill）

把 [`skills/`](skills/) 下 7 个目录复制到你的 Skills 目录（默认 `~/.codex/skills`，设了 `CODEX_HOME` 则为 `$CODEX_HOME/skills`），不要覆盖本地改动：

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

## 常用命令（`pipeline/` 确定性流水线）

详细参数与多项目用法见 [pipeline/README.md](pipeline/README.md)。

```bash
# 1. 静态门禁 G1（frontmatter / 链接 / 语法 / 护栏 / 35KB 核心预算 / golden schema）
python3 -B scripts/check_skills.py

# 2. 单任务运行（默认 antigravity Worker + codex Reviewer；缺 CLI/key 的可选 Reviewer 自动跳过）
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  enqueue-gh 12
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  --events-jsonl ~/.jacobin-pipeline/events.jsonl \
  run gh-12 --repo . --worktree-root /tmp/jacobin-worktrees \
  --worker-model antigravity --worker-cmd-json '["pipeline/wrappers/antigravity_worker.sh"]' \
  --reviewers-json "$(cat pipeline/default-reviewers.json)"

# 3. 独立盲审任意仓库的 git diff（直接在聊天里让当前助手当 Worker 时最常用）
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  review-diff --repo /path/to/app-repo --base-ref origin/main \
  --title "Review change" --author-model antigravity \
  --reviewer-card /path/to/jacobin/packs/connectivity/jacobin-connectivity-review/SKILL.md \
  --reviewers-json '[{"name":"codex-rv","model":"codex","cmd":["/path/to/jacobin/pipeline/wrappers/codex_reviewer.sh"]}]'

# 4. 定时巡检带标签 Issue（默认 dry-run；加 --execute --open-draft-pr 才真执行开 Draft PR）
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  poll-gh --repo /path/to/app-repo --worktree-root /tmp/app-worktrees --label auto

# 5. 门槛触发复盘（先只读回查 PR 状态：merged=正样本 / closed=负样本 / open=忽略；不达标直接退出，0 Token）
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  retro-check --sync-pr-states --min-gap-count 3 --min-batch-size 5
```

### 多模型入口（`pipeline/wrappers/`）
- **Worker（2 个）**：`antigravity_worker.sh`（默认：优先 `agy`，无则回退 `gemini`）、`codex_worker.sh`。
- **Reviewer（5 个，默认顺位见 [`pipeline/default-reviewers.json`](pipeline/default-reviewers.json)）**：`codex_reviewer.sh` → `claude_reviewer.sh` → `kimi_reviewer.sh` → `glm_reviewer.sh` → `deepseek_reviewer.sh`（后三者共用纯标准库 `openai_compat_reviewer.py`，缺 API key 时自动跳过并回传真实 `usage` Token）。

## 验证状态（诚实分层）

| 模块 | 当前状态 |
| --- | --- |
| G1 门禁 + 编排器 + `retro-check` + `openai_compat_reviewer.py`（mock HTTP / 缺失跳过） | `artifact_verified`（单测与 `check_skills.py` 全过） |
| `codex_reviewer.sh`（本机只读 `codex` 盲审） | `runtime_verified` |
| `antigravity_worker.sh` / `codex_worker.sh` / `claude_reviewer.sh` / `kimi,glm,deepseek` 真实 API / G2 行为评估 | `needs_measurement` |

## 进阶：私有经验库（默认关闭）

平时不想开后台也能轻量攒经验，手动初始化私有库即可（不进当前仓库，不自动改写 Skill）：

```bash
(
  set -eu
  umask 077
  jacobin_learning_root="${CODEX_HOME:-$HOME/.codex}/jacobin-learning"
  python3 skills/jacobin-methodology/scripts/init_library.py "$jacobin_learning_root"
  python3 skills/jacobin/scripts/learning.py --library "$jacobin_learning_root/.methodology" enable
)
```

详见 [learning-loop.md](skills/jacobin/references/learning-loop.md) 与脱敏提单助手 [`pipeline/report_issue.py`](pipeline/report_issue.py)（默认 `--dry-run`）。核心体积预算：`DEFAULT_MAX_CORE_MD_BYTES = 35,000B`（v0.6 从 `68,359B` 压至约 `28.8KB`）。
