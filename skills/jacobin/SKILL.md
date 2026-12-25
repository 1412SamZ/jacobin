---
name: jacobin
description: "协调 Codex 工程交付：澄清新增或修改需求，定义可量化验收，按预算复现 Bug 和回归、核实根因与修复证据，按需协调 Agent 交接。也用于复盘工作方法和评估 Skill。"
---

# Jacobin

`jacobin` is the entrypoint for a Codex engineering Skill bundle. Use it to scope a new feature or change, decide what counts as done and how to measure it, or handle a Bug with bounded reproduction, root-cause evidence, and regression verification. It can also coordinate handoffs, review reusable methods, and evaluate Skills when applicable.

Jacobin coordinates the work; it does not implement features or fixes on its own. The authorized main Agent or assigned worker implements them. Load only the member Skills needed for the task, and keep their responsibilities separate. Find the members alongside this Skill directory using the [bundle manifest](references/bundle-manifest.yaml), whose paths are relative to the manifest file.

## Bundle members

| Member | Responsibility |
|---|---|
| `jacobin-scope` | What is in scope, out of scope, dependencies, work packages, and owners |
| `jacobin-acceptance` | Candidate dimensions, user-confirmed acceptance, metrics, measurement methods, evidence, and pass/fail rules |
| `jacobin-defect` | Bug/回归诊断契约、复现预算、根因证据、最小变更审计、回归验收和缺陷记录；不直接实现修复 |
| `jacobin-coordination` | 1:1 Skill-Agent ownership, structured handoffs, event logs, and collaboration cost |
| `jacobin-methodology` | Discover, review, version, and reuse methods |
| `jacobin-upgrader` | Baselines, run traces, comparison, attribution, and regression-gated Skill improvement |
| `jacobin-review` | Android Automotive display review only; emit `not_applicable` and stop when that domain is absent |

## Default routing

For engineering work, use this route (members are conditional, not one worker apiece):

```text
jacobin-scope
  → jacobin-acceptance
  → select the team (below); jacobin-coordination only if dispatch or handoffs are needed
  → authorized implementation / verification / review
  → primary delivery → optional bounded learning check
```

**Fast Path (0→1 / solo / reversible prototype):** When all hold — single Agent or solo developer, 0→1 prototype or small reversible change, not a Bug/regression, no irreversible action / production data migration / billing / security / credentials / external publication / multi-team launch evaluation, and the user did not ask for a formal scope/JD or plan-only report — align with `jacobin-acceptance`'s small/reversible rule:

```text
1-page compact contract (scope & non-goals + feasibility preflight + method deviation if any + acceptance tiers & assumed unknowns)
  → at most 1 blocking clarification round (≤3 questions; skip if non-blocking or user already asked to build)
  → authorized implementation → verify by tier → primary delivery
```

Fast Path skips multi-section contract ceremony and marks `jd_research: not_applicable (<reason>)`, never rewriting draft contracts repeatedly once no blocking gap remains. It **never** skips feasibility preflight, proxy-vs-direct honesty, method-deviation records, or `artifact_verified` / `runtime_verified` / `user_verified` separation.

Route by intent. For a Bug, regression, incident, intermittent failure, or an unreproduced defect, insert `jacobin-defect` after scope and before acceptance. A feature request, ordinary change or quoted example alone is not a defect. For mixed requests, isolate the defect work and its evidence; don't use a feature test to close a Bug.

```text
jacobin-scope
  → jacobin-defect (reproduction, stopping rules, causal evidence)
  → jacobin-acceptance (confirm separate post-fix gates before editing)
  → authorized implementation only if requested and supported by evidence
  → defect + acceptance verification
  → primary delivery → optional bounded learning check
```

`jacobin-defect` owns the diagnostic record and stopping rules, not code ownership. Keep the same task ID, defect record version, budget counters and acceptance contract across any handoff. A diagnosis-only request stops before editing. On exhaustion report `not_reproduced` or `blocked` and stop; neither means fixed. Only confirmed gates with complete evidence can close the defect. A tenfold diff reduction is an optimization target only, never a release gate.

Use `jacobin-review` only when the request contains Android Automotive display code or an explicit request for that review. Do not use it as a generic Web, Python, network, or product reviewer.

## Low-priority learning

For an engineering task, automatically check at start for an already authorized methodology index. At most one quick lookup; use a method by default only if it is `validated` and its trigger, scope and exclusions match. No history search or candidate reuse by default.

After the primary outcome, check whether the task is terminal and has one new, useful, sanitized observation already supported by evidence. Skip for an opt-out, nonterminal or plan-only work, trivial work with no lesson, or a closing deadline. This check never blocks delivery. If eligible, [record once](references/learning-loop.md): at most one observation, one helper call, 30 seconds, and one optional final-report line. Use no extra tests, Agents, or retries. Without authorization for a private ledger, keep a useful lesson in the current response only, or omit it under budget pressure.

Three comparable independent tasks with the same evidenced Skill gap can queue a candidate; ordinary tasks never launch upgrades. Only in a separate authorized maintenance window, automatically claim at most one eligible candidate and run the [bounded comparison](references/learning-loop.md). Stop on insufficient evidence, expired budget, a critical failure, or an unchanged previously attempted input. Keep the in-use Skill unchanged until gates and authorization are satisfied. No background jobs or automatic GitHub publication are implied.

## Reflection abstraction levels

When the user asks for a review, retrospective, methodology summary, or Skill
improvement, first identify the requested abstraction level. Do not silently
replace a request for transferable ideas with an audit of fields, tools, or
workflow mechanics.

Use these levels separately:

1. **Execution review** — what happened, what was slow, what failed, and what
   evidence exists.
2. **Skill review** — which instruction, routing rule, acceptance gate, or
   artifact contract should change.
3. **Transferable abstraction** — what general principle or reusable way of
   thinking can be extracted from the case, including where it does not apply.

For a transferable-abstraction request, lead with this chain:

```text
case fact → judgment → general principle → boundary/counterexample → reusable method
```

Keep the case and the abstraction distinct. A principle inferred from one case
is `candidate`, not `validated`; it becomes reusable only after the user confirms
the intended abstraction or comparable cases support it. Never turn a successful
fixture, one user's preference, or one tool's behavior into a domain-wide rule.

Before proposing Skill edits, restate the user's expected output in one sentence
and check it against the response. If the user asks for general ideas, answer the
general ideas first; Skill changes are a separate proposal with rationale,
non-goals, evidence, and rollback. If the requested level is ambiguous, present
the possible levels and ask one focused question rather than choosing the most
mechanical one.

## Who does the work?

The main Agent makes the staffing decision; children do not recursively staff their own packages unless assigned orchestration explicitly. Apply these rules in order:

1. **User override first.** If the user directs “single Agent”, “no subagents”, “只用一个 Agent”, “不用子 Agent”, or equivalent, do all work on the main Agent. Zero children: no creation, reuse or delegated review/testing. Judge intent, not keywords in quoted text, code or fixtures. A plan-only/no-execution request stays a plan.
2. **Otherwise, size the team automatically.** Apply the per-package criteria in `jacobin-scope/references/multi-agent-protocol.md`: ownership and independent outcomes, dependencies/shared writes, value of parallel work or independent verification versus handoff cost. Combine tightly coupled work; small or serial tasks may need zero children. Choose bounded responsibilities before counting people; do not count Skill names, files or the main Agent. Count each reused worker only once.
3. **Act on the decision.** When independent packages justify workers, use the available delegation tools to assign them as soon as their inputs are ready. Prefer matching idle workers; create the remaining workers as needed. State the split as an update, not an approval question. The user need not request parallelism or choose a headcount. Respect higher-priority permissions, available slots and user limits: stage packages or keep them on the main Agent; never bypass a restriction. If dispatch is unavailable/fails, state why and continue any authorized work without claiming it was delegated.
4. **Make the result observable.** Give planned vs actually assigned child counts, each assignment's role, and any reason for a difference. Count actual children only from successful tool results (creation or reuse); never count a proposal, failed call, or the same worker twice. For a zero-child run, a single sentence giving the reason suffices.

## Required behavior

1. Preserve the current user request verbatim or by a stable reference before interpreting it. Do not substitute an example or fixture for the task. For illustrative examples, separate the shared requirement, sample details, and explicit limits. Check a comparable case before special-casing; restrict behavior only for explicit scope or a real domain difference. See [example-scope](../jacobin-methodology/references/example-scope.md) for the check and its boundaries.
2. Ask only high-leverage questions, but when a concept is vague, first offer candidate dimensions, candidate metrics, candidate methods, evidence, confidence, and missing information. They remain `inferred` or `proposed` until the user confirms them.
3. Keep scope and acceptance separate: scope decides what to do; acceptance decides what counts as done.
4. Register each participating Agent with one primary Skill, one responsibility, and one bounded read/write domain. If the coordinator also implements or verifies, report the run as not strict 1:1.
5. Pass versioned artifacts and structured events between members. A handoff is not an acceptance result; require acknowledgement and record rejected, blocked, superseded, and not-applicable states.
6. Do not call a result `passed`, `validated`, or `improved` without the relevant evidence, denominator, conditions, and baseline.
7. Do not turn a successful test fixture into a universal domain rule. Add a method to the methodology library only with trigger, scope, exclusions, evidence, and rollback.

## Final report

Return a compact report containing:

- current request and any confirmed interpretation;
- requested abstraction level (`execution_review`, `skill_review`, or
  `transferable_abstraction`);
- for a retrospective, the separation between case facts, judgments,
  transferable principles, boundaries/counterexamples, and reusable methods;
- members loaded and members explicitly not applicable;
- scope and acceptance artifacts;
- Agent registry and handoff status;
- verification evidence and unresolved unknowns;
- method reuse or new method candidate;
- quality/efficiency metrics, with `unknown` where no baseline exists;
- next cheapest check and whether the result is accepted, conditional, failed, or blocked.

The bundle does not grant extra permissions, silently change user priorities, or require every task to use every member.
