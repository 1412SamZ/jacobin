# Reflection abstraction levels

Load this reference only when the user asks for a review, retrospective, methodology summary, or Skill improvement. Do not silently replace a request for transferable ideas with an audit of fields, tools, or workflow mechanics.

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

Keep the case and the abstraction distinct. A principle inferred from one case is `candidate`, not `validated`; it becomes reusable only after the user confirms the intended abstraction or comparable cases support it. Never turn a successful fixture, one user's preference, or one tool's behavior into a domain-wide rule.

Before proposing Skill edits, restate the user's expected output in one sentence and check it against the response. If the user asks for general ideas, answer the general ideas first; Skill changes are a separate proposal with rationale, non-goals, evidence, and rollback. If the requested level is ambiguous, present the possible levels and ask one focused question rather than choosing the most mechanical one.
