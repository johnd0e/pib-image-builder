---
name: pib-plan-management
description: Maintain PIB builder implementation plans and backlog decisions. Use when creating, reviewing, updating, completing or retiring repository plans.
---

# PIB plan management

Use the backlog for current work, plans for scoped execution, and maintained
guides for current operating instructions. Keep each fact with its owner.

## Create or revise a plan

- Check the backlog, existing plans, relevant guides and source before adding
  a plan. Reuse an existing plan when it covers the same result and stage.
- Put the expected result, priority and next action in the backlog. Create a
  separate plan when dependent stages, an important choice, or independent
  acceptance need coordination. Link the plan to its source backlog item.
- State the goal, scope, dependencies, proposed changes, validation and
  acceptance criteria. Separate decisions still needed from work ready to
  execute. Record the baseline revision when it matters.
- Keep one current plan for a given result and stage. Research, implementation
  and verification plans may coexist when each has a distinct deliverable.
  Name the canonical plan and state what evidence allows work to pass from
  research to implementation or from implementation to acceptance.
- When plans conflict, compare their purpose and stage. Resolve the conflict
  in the canonical plan and link related verification work. Do not silently
  turn a prerequisite into a post-implementation acceptance test, or vice versa.
  For parallel plan versions, choose a successor, transfer unique work and
  evidence, and mark the predecessor superseded with a link.
- Update existing steps when the approach changes. Avoid appending a second
  plan for the same work. Record separate experiments only when they answer an
  unresolved question and specify the result to collect.

## Track decisions and evidence

- Record a decision's state and rationale when it changes scope, dependencies,
  operating behavior or an external commitment. Link accepted decisions to
  their implementation plan. A decision does not itself authorize lab or
  production operations.
- Mark progress only from evidence. Distinguish source inspection, test
  assertions, an executed test, CI, host acceptance and physical acceptance.
  Code containing a check proves that the check exists. A test run proves its
  result only for the recorded revision and environment.
- For each acceptance criterion, record the required stage and sufficient
  evidence. Where outcomes matter, record the revision, environment, command
  or artifact, result and limitations. Use `passed`, `failed`, `pending`,
  `not applicable` or an explicitly approved scope change accurately.
- Reuse earlier test results when the revision, environment and inputs still
  cover the criterion. Request a new run only when they do not.

## Complete, pause or retire a plan

- `Complete` means the agreed deliverable exists and its required criteria are
  satisfied, or the owner explicitly changed scope and placed every remaining
  item in an appropriate backlog entry or successor plan.
- If an in-scope required criterion is pending, keep the plan active and record
  its blocker and next action. For an independently deferrable item, record
  why it is separate, where it moved, who owns or will assign it, and its
  resume trigger. Preserve the completed portion's evidence.
- For `cancelled`, record the reason, partial results and disposition of open
  work. For `superseded`, link the successor and identify transferred or
  intentionally dropped scope.
- Move current operating guidance and lasting decisions to their canonical
  guides. Remove a plan once it has no actionable or uniquely useful content,
  relying on Git history when no ongoing reference or audit need justifies a
  separate record. Before moving or removing it, check inbound links, heading
  anchors and non-Markdown references. Preserve unique evidence in the
  successor or cite its exact Git revision and path.
- Review links and the diff. Report completed, pending, transferred and
  cancelled work with its evidence and destination. Obtain authorization for
  changes outside the requested scope.

Simple tasks can use just a backlog entry and a verifiable result. Status
labels, separate decision records, results files and multiple plans are
optional when they make a real dependency or evidence boundary easier to
follow.
