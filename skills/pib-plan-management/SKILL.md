---
name: pib-plan-management
description: Maintain PIB builder implementation plans and backlog decisions. Use when creating, reviewing, updating, completing or retiring repository plans.
---

# PIB plan management

Use the backlog for current work, plans for scoped execution, and maintained
guides for current operating instructions. Keep each fact with its owner.

## Create or revise a plan

- Check the backlog, existing plans, relevant guides and source before adding
  a plan. Reuse an existing plan when it covers the same decision.
- State the goal, scope, dependencies, proposed changes, validation and
  acceptance criteria. Separate decisions still needed from work ready to
  execute. Record the baseline revision when it matters.
- Update the existing steps when the approach changes. Avoid appending parallel
  plans for the same work. Record distinct experiments only when they answer
  an unresolved question, with an explicit result to collect.
- Mark progress only from verified evidence. Distinguish source review, local
  tests, CI and physical acceptance. Record commands, outcomes and remaining
  limitations where the result will be used.

## Complete or retire a plan

- Compare its acceptance criteria with the current code, documentation and
  available results. Do not infer completion from a commit title or a checked
  box alone.
- Move current operating guidance and lasting decisions to their canonical
  guides. Return unfinished work to the backlog or an active plan with a clear
  owner and next step. Preserve unique evidence needed to understand decisions.
- Once nothing actionable or uniquely useful remains, propose removing the
  plan or retaining a short decision record. Git retains prior versions.
  Preserve a separate record only when ongoing references or audit needs
  justify it. Check inbound links, including heading anchors and non-Markdown
  references, before moving or removing a file.
- Review the diff and validate links. Report what was completed, deferred or
  retired and where remaining work lives. Obtain authorization for changes
  outside the requested scope.
