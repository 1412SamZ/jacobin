---
name: jacobin-acceptance
description: Turn vague goals into user-confirmed, measurable acceptance contracts before and during AI work. Use when completion must be judged, especially when success is described as better, faster, cleaner, or higher quality. Define metrics, measurement protocols, constraints, evidence, and pass/fail rules without replacing domain execution or user priorities.
---

# Quantified Acceptance

本 Skill 只负责“做到什么算完成、怎么测、需要什么证据”。范围、工作包、岗位和优先级由 `jacobin-scope` 提供；不要重新定义项目范围。

## Purpose

Make the meaning of “done” explicit enough that an AI can act, a person can verify the result, and another agent can continue the work without guessing. This skill is cross-cutting: a domain skill decides how to perform the work; this skill makes the delivery testable.

Do not confuse a metric with a method. A statement such as `p95 latency <= 100 ms` is incomplete until it says what starts and ends the clock, how samples are collected, under which conditions, and what evidence proves the result.

## Ambiguous-goal decomposition (required)

When the user gives a vague concept or adjective (for example “high performance”, “stable”, “easy to use”, or “better”), do not turn the nearest example, keyword, or familiar domain template into a requirement. First produce a bounded set of candidate dimensions inferred from the user's actual words and context. Use [references/inference-schema.md](references/inference-schema.md).

Every candidate dimension must include `dimension`, `source_span`, `reason`, `confidence`, `missing_information`, and `status: inferred`. For each dimension, propose metric kinds and measurement approaches, but keep them `proposed` until the user selects or confirms them. A measurement method is conditional on the selected dimension; no single example metric is a global default.

The first response to an ambiguous goal must contain both useful candidate goals/metrics/methods and no more than three questions whose answers could change the acceptance decision. Do not block with a generic questionnaire when useful candidates can be offered. Do not present inferred dimensions as user requirements.

## Operating principles

- The user owns the desired outcome, priorities, trade-offs, and final acceptance. The agent may propose metrics and methods, but must not silently choose business priorities.
- Convert adjectives into observable criteria. “Fast”, “good”, and “beautiful” are intent, not acceptance.
- Do not invent precision. Mark values as `confirmed`, `proposed`, `assumed`, `unknown`, or `not applicable`.
- Prefer a direct measure of the desired outcome. If using a proxy, state what it can and cannot prove.
- Preserve non-regressions and constraints explicitly. An optimization that meets one number while damaging an invariant is not a pass.
- Do not force every task into a single numeric score. Use counts, rates, binary checks, categorical outcomes, or anchored rubrics when they fit better.
- Evidence outranks self-report. Do not call a criterion verified without the observation, artifact, test result, trace, or review record that supports it.
- When a metric could pass while the user would still reject the result, surface that counterexample and ask what is missing.

## 关键验收门槛

把验收结果分成三个层级，不要用较低层级的证据替代较高层级的证据：

```text
artifact_verified    源码、测试、构建产物或静态契约已验证
runtime_verified     目标设备、部署环境或真实集成链路已运行
user_verified        用户核心任务在约定场景中完成
```

`overall` 只能取适用层级中的最低状态。关键运行层级为 `unknown` 或 `blocked` 时，整体只能是 `conditional` / `unverified`，不能写成 `passed`。如果任务只要求产物交付，可以明确把验收范围限定为 `artifact_verified`，不能暗示运行层级也已通过。

凡是会删除、合并或改写输入内容的实现，都要在验收契约中列出语义不变量和对抗样例。至少覆盖适用的否定、条件、数字/名称、时间改口、主客体反转和表面相似但事实不同的输入；关键事实错误数大于零时直接失败，不能被平均分抵消。

如果实际实现偏离了用户点名的方法或技术路线，验收记录必须同时写出偏差、原因、是否得到确认，以及验收的是用户结果还是指定方法本身。没有这条记录时，不得把替代实现标为“按原方案完成”。

## Workflow

### 1. Parse the request

Extract the objective, affected object or user, scope, non-goals, constraints, dependencies, and any existing baseline or target. Separate facts supplied by the user from inferences and proposals.

Record the user's wording and task identity before interpreting it. Never substitute a previously discussed example or a test fixture for the current request.

If the request is only exploratory, do not pretend that a delivery contract has already been authorized. Offer a draft contract and identify what would need confirmation.

### 2. Draft the acceptance contract

For each acceptance item, define as many of these as apply:

- outcome and object in scope;
- metric or criterion, with a plain-language definition and unit when relevant;
- baseline, reference, or comparison set;
- target, range, tolerance, or pass/fail condition;
- measurement protocol: start event, end event, sampling, statistic, tool, and environment;
- constraints and non-regressions;
- required evidence and who/what can produce it;
- status of every value and assumption.

Read [references/acceptance-contract-schema.md](references/acceptance-contract-schema.md) when a structured contract is useful or another agent must consume the result.

### 3. Ask only high-leverage questions

Ask the smallest set of questions whose answers could change the acceptance decision. Usually begin with no more than three. Ask about outcome, boundary, target, comparison, constraints, or evidence—not implementation details that the agent can choose.

When the user does not know a metric or method, propose two or three viable alternatives. Explain what each can establish, what it cannot establish, and what evidence it requires. Keep the alternatives explicitly provisional until the user selects or approves one.

### 4. Confirm readiness

Present a concise contract for confirmation. Distinguish:

- `draft`: useful proposal, not yet accepted;
- `confirmed`: the user has accepted the relevant target and conditions;
- `blocked`: a missing decision or permission prevents reliable execution;
- `verified` / `failed`: evidence has been checked against the confirmed rule.

Do not label a contract ready when a critical target, boundary, measurement method, or invariant is unresolved. Non-critical unknowns may remain visible as assumptions with an owner and a follow-up.

If the user already supplied an explicit target and usable conditions, treat those parts as confirmed rather than asking for ceremonial approval. For small, reversible tasks with an obvious acceptance condition, state the condition and proceed; reserve blocking questions for decisions that could change the result or invalidate verification.

### 5. Keep the contract active during execution

Before modifying or optimizing something, establish a comparable baseline when the task depends on improvement. Keep inputs, environment, measurement boundaries, and quality constraints stable between baseline and re-test unless the contract explicitly changes them.

Relate significant actions and investigations to one or more acceptance items. If new evidence changes the likely outcome, update the contract as a versioned proposal and return the changed trade-off to the user instead of silently lowering the bar.

For diagnosis, do not claim a root cause from a source-code location alone. Pair code inspection with a reproduction, runtime observation, profile, trace, or test that supports the causal claim.

### 6. Verify and hand off

At completion, report each criterion with:

- the confirmed rule;
- the observed result and units;
- the exact conditions and sample scope;
- the evidence location or artifact;
- pass, fail, or unverified status;
- remaining uncertainty and the cheapest next check.

“Implemented”, “looks better”, or “tests passed” is not a substitute for this comparison. If evidence is incomplete, say what was and was not established.

## Measurement guidance

Use [references/measurement-playbook.md](references/measurement-playbook.md) when selecting a method. At minimum, make the following explicit:

- what event starts and ends the observation;
- whether the measure is direct or a proxy;
- how many observations are collected and whether warm-up or exclusion rules apply;
- the environment and inputs;
- the aggregation or scoring rule;
- the artifact that another person can inspect.

For latency, do not present p50 or p95 as if they were a measurement method. Define the clock boundaries and sampling protocol first. For quality or subjective work, anchor each rating level with observable examples or a reference set. For optimization, measure the same scenario before and after and include guardrails for regressions.

## Output contract

Use a compact human-readable table or YAML/JSON when another tool or agent needs to consume the result. Keep user-confirmed values separate from agent proposals. A useful response normally contains:

1. the current conclusion and what is still unknown;
2. the draft or confirmed acceptance contract;
3. the minimum questions or decisions blocking confirmation;
4. the evidence plan and final pass/fail rule.

For ambiguous goals, add `inferred_dimensions` before the acceptance contract. Preserve source evidence, confidence, missing information, candidate metrics, and candidate measurement methods.

Do not add a long checklist merely to appear rigorous. Include only fields that can change the decision or make verification reproducible.

## Interaction with other skills

Load and follow domain-specific skills when they apply. Treat this skill as the acceptance layer: merge their domain constraints and tests into the contract, but do not override user-approved priorities. If another skill provides an implementation workflow without a measurable completion rule, add the missing rule and evidence plan before declaring the task complete.
