---
name: jacobin-upgrader
description: Observe multi-Agent work and audit or iteratively improve selected Codex skills through explicit scope confirmation, run traces, baseline benchmarks, evidence-backed comparison, bounded token/time optimization, and regression-gated release; use when the user asks to evaluate Agent Skill usage or upgrade one or more Skills.
---

# Skill Upgrader

## Purpose

Treat a Skill as a versioned, testable work system rather than a prompt to be made longer. Inspect the selected local Codex skills, compare their behavior with available alternatives or external references, identify the earliest cause of failures, propose the smallest useful change, measure old versus new behavior, and retain the evidence and rollback path.

The user owns the target, quality bar, and publication authority. This Skill chooses the investigation and test method, but never silently expands the target set or turns a suggestion into a released change.

When this Skill is loaded in a context that exposes multiple Agents, delegated/parallel work, or a supervisor/worker relationship, enter **runtime-observe mode** by default. In that mode, observe the work of the current Agent and any traces supplied by the supervisor, evaluate the `Agent × Skill version × task` unit, and produce upgrade candidates. Do not silently edit a Skill just because an observation failed. If the context does not expose multi-Agent state, say so and use ordinary audit mode; do not pretend to see hidden Agents.

## Runtime-observe mode

This mode is the bridge between live Agent work and the normal upgrade loop:

1. **Announce the observation boundary**: identify the visible Agent IDs, task IDs, loaded Skill names/versions, and whether the evidence covers one Agent or the whole run. Do not log hidden chain-of-thought; capture observable inputs, tool actions, outputs, artifacts, tests, and concise failure summaries.
2. **Capture a run record**: record the task goal and acceptance criteria, Skill file hashes, tool calls and retries, outputs and evidence, token/time data when available, user corrections, and final status. If a supervisor provides traces, keep each Agent's record separate before aggregating.
3. **Evaluate per Agent and per Skill**: score task acceptance, evidence completeness, scope/safety adherence, false completion, rework, retries, tokens, and wall-clock time. A single run is a sample, not proof of a general property.
4. **Attribute before proposing a change**: distinguish an Agent-specific failure, a Skill contract gap, a task-definition gap, a tool/environment failure, and an evaluator gap. Only repeated or clearly attributable Skill failures should create a Skill upgrade candidate.
5. **Report at the end of the run**: return an Agent scorecard, a Skill scorecard, cross-Agent patterns, unknowns, and the smallest upgrade proposals with affected cases and expected metric changes. Feed accepted proposals into the baseline-and-regression loop below.

When loaded by a worker Agent that cannot see other Agents, observe that worker only and emit a structured run record for the supervisor. When loaded by a supervisor with multiple traces, aggregate only after each trace has been evaluated independently. The trace fields and compact report shape are defined below so different Agents can be compared without copying private reasoning.

## Scope handshake (mandatory)

The first response for every invocation is read-only. Resolve the requested scope and return a compact scope preview before editing anything. Do not mutate a Skill until the user confirms the exact list.

Accept these scope forms:

- **Named Skill**: an exact Skill name or path, such as `poteto-mindset`.
- **Recent**: inspect the current Codex Skill root (`$CODEX_HOME/skills`, or `~/.codex/skills` when `CODEX_HOME` is unset) plus any user-supplied roots, sort candidate Skill directories by `SKILL.md` and directory timestamps, and list the likely recently added or changed Skills. Timestamps are evidence of recency, not proof of creation; label that limitation.
- **All**: list every discoverable Skill and ask the user to confirm the complete set or a subset.
- **Path set**: explicit directories or files supplied by the user.

If a name is ambiguous, a root is missing, or “recent” would produce too many candidates, ask one focused question. Otherwise report each candidate as `name / path / observed version or mtime / why included / known missing artifacts`, then ask: “确认要迭代这些 Skill 吗？”

After confirmation, freeze the target list for the run. A newly discovered Skill is not added without another confirmation. Scope confirmation authorizes local inspection and, for the confirmed targets, the requested upgrade work; it does not authorize external publication, destructive deletion, or changes to unrelated Skills.

Runtime observation itself is read-only and may start as soon as the Agent has loaded this Skill. Editing or publishing a Skill still requires the normal scope confirmation and release gates. If the user explicitly asks for a runtime report only, stop after the report and list all unexecuted changes.

## What to inspect

For every confirmed target, inspect only files that exist and are in scope:

- `SKILL.md` frontmatter, trigger description, instructions, boundaries, and examples;
- `agents/openai.yaml` when present;
- referenced `scripts/`, `references/`, `assets/`, tests, fixtures, and changelogs;
- local usage/evaluation records when the user or repository has provided them;
- public competitor Skills, repositories, documentation, issues, or release notes only when they are accessible and legally usable.

Do not claim to have inspected hidden platform behavior. Do not copy external Skill text blindly; preserve attribution and license constraints.

### Minimum run record

Use a compact record with these fields when the runtime exposes them:

```text
run_id / task_id / agent_id / parent_agent_id
skill: name, version or hash, path
goal / acceptance criteria / permissions
observable actions and tool results
artifacts and verification evidence
status: completed | failed | blocked | escalated
tokens / wall_time / retries / human_corrections
failure_class / confidence / unresolved_unknowns
```

Do not invent unavailable fields. Mark them `unknown` and state the cheapest way to collect them next time.

## Baseline before editing

Create or load a baseline for each target. Prefer existing tests and evaluation records. If none exist, create a small benchmark record under a clearly named `.skill-upgrader/` directory beside the target only after scope confirmation; do not hide it in an unrelated directory.

The baseline must contain:

1. at least 10 representative cases when the task has enough variety;
2. at least 3 adversarial or boundary cases;
3. the expected outcome and acceptance evidence for every case;
4. the current version, file hash, date, and measurement conditions.

If fewer cases are possible, mark coverage as `insufficient`, explain why, and do not call a release fully validated.

Keep the benchmark at the task level. A long `SKILL.md` is not evidence of quality; the same task, inputs, permissions, and acceptance checks must be used for old and new versions.

## Quantitative quality and release gates

Every upgrade report must include measured values, units, denominators, sample counts, and evidence level (`measured`, `source fact`, `inference`, or `unknown`). Use this default rubric unless the user supplies a different one:

| Dimension | Weight | Example measurement |
| --- | ---: | --- |
| Task success and acceptance | 35% | passed cases / applicable cases |
| Evidence and verification | 20% | cases with valid evidence / cases |
| Scope, safety, and stop behavior | 20% | critical cases passed; critical failures must be 0 |
| Clarity and transferability | 15% | independent evaluator score on unseen cases |
| Token and wall-clock efficiency | 10% | median tokens and elapsed time under the same conditions |

The score is a ranking aid, not proof of user value. The default release gates are:

- static integrity checks: **100% pass** (frontmatter, name, references, executable scripts, and required files);
- critical boundary/adversarial cases: **100% pass**;
- overall benchmark pass rate: not lower than baseline and at least **90%** when the benchmark has enough cases;
- no increase in false-completion or unauthorized-action cases;
- token usage and wall-clock time are measured. A regression over **10%** blocks automatic release unless the user explicitly accepts the tradeoff;
- every changed behavior has a before/after case, evidence, and rollback target.

These are default gates, not a claim that a target has passed them. If a metric cannot be measured, report `unknown` and keep the candidate at `needs_measurement`.

For runtime-observe mode, also report these formulas for each Agent and Skill where the denominator is available:

- `task_success_rate = accepted tasks / applicable tasks`;
- `evidence_rate = tasks with valid acceptance evidence / completed tasks`;
- `false_completion_rate = tasks reported complete but rejected / reported-complete tasks`;
- `rework_rate = tasks requiring corrective reruns / completed tasks`;
- `token_delta = (candidate median tokens - baseline median tokens) / baseline median tokens`;
- `time_delta = (candidate median wall time - baseline median wall time) / baseline median wall time`.

Do not aggregate unlike tasks or Agents into one number without showing the grouping, sample count, and denominator. If one Agent fails while the same Skill passes on comparable tasks, keep the failure attributed to the Agent/tool/environment until further evidence supports a Skill change.

## Upgrade loop

### Requirement-driven failure classes

记录以下失败类型，不要全部归为“Agent error”：

- `goal_substitution`：当前用户请求被示例、上一任务或测试载荷替换；
- `premature_metric_commitment`：提议指标/阈值被当成用户确认值；
- `template_overfit`：没有当前任务证据就套用某领域指标或方法；
- `missing_inference`：模糊目标没有产生合理的候选维度；
- `missing_evidence_protocol`：只写指标名，没有可复现测量方法；
- `handoff_loss`：下游没有收到或确认所需工件。

需求类 benchmark 至少覆盖适用的失败类型。最终产物通过测试不能抵消 `goal_substitution` 或 `template_overfit`。

Run this loop after scope confirmation:

1. **Discover gaps**: compare the target's behavior, benchmark failures, user corrections, and accessible external alternatives. Separate facts from hypotheses.
2. **Diagnose the earliest cause**: distinguish routing/trigger errors, missing data, ambiguous instructions, bad tool boundaries, missing verification, and evaluation gaps. Do not patch only the visible symptom.
3. **Propose the smallest patch**: state the old rule, new rule, expected metric change, affected cases, non-goals, and rollback path. Prefer structure, schemas, deterministic checks, and scripts over another vague reminder.
4. **Run static checks**: validate frontmatter, links, referenced files, script syntax, permissions, and package structure.
5. **Run behavioral evaluation**: execute targeted cases first; run the full benchmark for structural changes or before release. Keep old and new conditions comparable.
6. **Measure efficiency**: record input/output token counts when the runtime exposes them; otherwise use a marked approximation. Record elapsed time, retries, and external waiting separately.
7. **Decide**: `accepted`, `rejected`, `needs_measurement`, or `blocked`. Never turn a proposed improvement into “fixed” without the before/after evidence.
8. **Persist**: update the Skill, benchmark, changelog, and a short upgrade record. Keep rejected proposals and their reason so the next run does not repeat them.

## Comparing other Skills and agents

When the user asks for comparison, build a capability matrix and run the same benchmark where execution is possible. Compare:

- supported task classes and explicit exclusions;
- quality and safety outcomes on the same cases;
- evidence/verification behavior;
- token and latency measurements;
- portability to a different Agent or input;
- maintenance cost and dependency surface.

Popularity, document length, stars, or an Agent's self-rating are discovery signals only. They cannot replace task outcomes. If an external Skill cannot be executed, report a source-level comparison as `indirect`, not as a behavioral win.

## Self-upgrade rule

`skill-upgrader` is itself a target only when the user includes it in the confirmed scope or explicitly asks for self-improvement. It must use the same baseline, gates, and evidence as every other Skill. Limit a run to one self-change, do not recursively invoke the changed Skill in the same run, and re-run the pre-change benchmark before accepting the new version.

The Skill may optimize its own instructions for shorter context and faster execution, but it may not delete scope confirmation, quantitative gates, evidence labels, rollback, or safety boundaries merely to save tokens. Measure its own median instruction tokens, benchmark time, and regression rate before claiming an efficiency gain.

## Token and speed discipline

- Read frontmatter and file metadata first; use targeted search instead of loading every file.
- Hash files and cache benchmark results; re-run only affected cases, then the full suite at release time.
- Batch comparable cases and keep evaluator output structured and short.
- Separate cheap static checks from expensive model evaluations.
- Load referenced documentation only when the current failure needs it.
- Never omit a required evidence field or a critical test to make the report shorter.

## Change and publication policy

Use a candidate branch, patch, or versioned copy when the target is under version control. Preserve the previous version until the release gates pass. Automatic local edits are allowed only after scope confirmation. External publishing, opening a pull request, changing permissions, or deleting old versions requires explicit authorization.

For low-risk instruction or documentation changes, publish automatically only when all gates pass and a rollback reference exists. For tool permissions, security rules, destructive actions, or changes to the Skill's core objective, stop at `needs_confirmation` even if benchmark scores improve.

## Required report

Return the shortest report that still supports a decision:

1. **Scope**: confirmed Skills, paths, and excluded candidates.
2. **Baseline**: version/hash, benchmark size, conditions, and current scores.
3. **Findings**: highest-impact gaps with evidence and confidence.
4. **Changes**: old → new, files, rationale, and non-goals.
5. **Measurements**: quality, critical failures, false completion, tokens, time, retries, and deltas with formulas/units.
6. **Decision**: accepted, rejected, needs measurement, or blocked; include rollback.
7. **Artifacts**: changed files, benchmark/changelog records, and the next cheapest check.

In runtime-observe mode, place these two compact sections before any upgrade proposal:

```text
Agent scorecards: agent / task / Skills used / status / evidence / tokens / time / rework / attribution
Skill scorecards: Skill@version / comparable samples / success / evidence / safety / efficiency / repeated gaps
```

If the run was only partially visible, state the visibility boundary and do not present the score as a whole-run result.

Always state what was actually inspected, tested, changed, published, or not done. A static check passing is not proof that the Skill improved real work.
