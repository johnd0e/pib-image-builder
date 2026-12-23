# Documentation Structure Review Implementation Plan

> Use the checkboxes as review checkpoints. The deliverable is a local assessment for review.

**Goal** — Produce a dependency map and a proposed documentation structure for the PIB image builder.

**Scope** — Implement [Evaluate a simpler documentation structure](backlog.md#evaluate-a-simpler-documentation-structure) by creating `docs/documentation-structure-review.md`. A later change can apply the recommendations after review.

**Starting point** — The initial inventory was taken at `99aeab1`. Record the current revision when starting the assessment. Use Markdown and Git's tracked-file inventory. Work from the checkout without running any commands copied from operator guides.

## 1. Inventory the documentation

- [ ] Run `git rev-parse --short HEAD`, `git status --short` and `git ls-files '*.md'`. Reconcile the list with these groups and include subsequently added files.
  - Entry points and navigational constraints — `README.md`, `AGENTS.md`, `docs/backlog.md`.
  - Human workflows — `docs/deploy-builder.md`, `docs/host-setup.md`, `docs/runner-operations.md`, `docs/portable-builder.md`, `docs/release-workflow.md`, `docs/first-boot.md`.
  - Acceptance procedures and records — `docs/portable-builder-validation.md`, `docs/portable-builder-acceptance.md`, `docs/portable-builder-and-shared-cache-plan.md`.
  - Design and reference — `docs/architecture-image-build.md`, `docs/dependency-lifecycle-policy.md`, `docs/device-identity.md`, `docs/installer-parity.md`, `docs/maintaining-image-recipe.md`.
  - Skills and experiments — `skills/pib-image-builder-runner/SKILL.md`, `skills/pib-image-builder-workflow/SKILL.md`, `skills/pib-release-parity/SKILL.md`, `KVM/README.md`.
- [ ] Add one inventory row per tracked Markdown file to the assessment. Record path, audience, purpose, current authoritative topics, and proposed disposition. Classify each file as a maintained guide, reference, skill, decision, dated plan or experiment based on its content and tracked references.
- [ ] Map links among those files. Search Markdown inline, reference-style, and anchor links, including relative paths and this repository's own GitHub URLs. Search file basenames in tracked files to catch path references in code spans, workflow text, and non-Markdown configuration. Walk the links once from `README.md` and record other entry points used by operators, agents, or contributors. Separate navigational links from incidental references and record unresolved links with their source.

**Checkpoint** — Every tracked Markdown file is represented, and every orphan candidate has been checked for explicit entry-point or reference use.

## 2. Compare workflows and identify canonical owners

- [ ] Walk the paths a reader takes for fresh host setup, manual build and publication, runner repair, offline first boot, and upstream installer parity. For each, record the starting page, jumps needed to complete the task, and the page that currently carries the instructions.
- [ ] Compare host provisioning, runner setup and recovery, publication, and validation across the relevant pages and skills. Record exact sections for duplicate or conflicting details. Where guidance conflicts, inspect the invoked local entry point or workflow and distinguish what it does in the checkout from behavior requiring a live host. Pay particular attention to preflight and installed-helper refresh in the host guides, build and publication completion in the release guide and workflow skill, and automated versus physical acceptance in the portable builder documents.
- [ ] Propose a canonical owner for each operational procedure or decision. Keep commands, prerequisites, and recovery guidance usable by human operators. Identify agent-only sequencing and completion checks suitable for a skill and give each affected skill a link to the authoritative human guidance. Identify any specialist pages that deserve to remain directly accessible despite few inbound links.

**Checkpoint** — Each overlap or proposed removal has named source sections, an explicit owner and a destination for any unique content.

## 3. Propose the structure and validate the assessment

- [ ] Include a proposed entry-point outline and one disposition per existing file. For pages proposed for merging, shortening or archiving, name the surviving document and sections, planned link changes and any historical information to retain. Compare today's route and the proposed route for each workflow from step 2. Explain where keeping a separate reference helps navigation or preserves useful history.
- [ ] Identify the order of potential follow-up navigation, consolidation, and skill edits. Record why each is worth doing and where maintainer judgment is needed. Stop at this review deliverable.
- [ ] Open and verify all internal links added in the assessment, including any heading fragments. Use `git diff --check` and inspect `git diff --no-index --check -- /dev/null docs/documentation-structure-review.md` while the new file is untracked. An untracked file differs from `/dev/null`; expect no whitespace diagnostics. Check `git status --short` against the starting state. Expected new work is the assessment; any pre-existing changes remain intact. Record the inventory revision and the validation results in the handoff.

**Acceptance** — The assessment has a current inventory and dependency map, evidenced duplication and navigation gaps, a smaller proposed structure, an explicit split between agent procedures and human references, and a migration recommendation ready for review. Delivery requires local document checks. Runtime, CI dispatch, physical testing, and the proposed restructuring are outside this review.
