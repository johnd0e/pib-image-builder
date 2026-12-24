# Documentation structure review

## Scope and evidence

This is a proposal for maintainers. It does not move or delete files. The
inventory starts at `fcade09` (the optimization plan is included). The earlier
review plan used `99aeab1` as its starting inventory. Only repository source and
documentation were inspected. No host commands, builds, deployments or hardware
tests were run.

The link map below records direct Markdown navigation between repository
Markdown files, including links to this repository's main branch. It omits
self-links, external sites and links to non-Markdown files. The assessment itself
is excluded from the map to avoid making every page appear reachable. Git
tracked filenames and references outside Markdown were also searched for
review-plan names. Skills and AGENTS.md are independent entry points even when
README does not link to them.

## Findings and proposed owners

1. **Provisioning has three overlapping entry points.**
   [Deploy](deploy-builder.md#check-and-provision-the-host) and
   [host setup](host-setup.md#provisioning-sequence) repeat bootstrap and
   health-check steps that are also in
   [portable host setup](portable-builder.md#host-setup).
   Keep portable setup as the authority for account, storage, bootstrap and
   migration. Keep deploy as a short first-success walkthrough linking to it.
   Keep host setup for health checks, installed-helper refresh and repair.
   The runner skill should sequence these steps and point to their owners.
   The source of `scripts/prepare-run.sh` stages the checkout under locks,
   while the privileged snapshot is separately installed. Do not describe
   staging as automatic upstream synchronization. The
   [trusted sync plan](builder-trusted-recipe-sync-plan.md) is a proposal.
2. **Navigation has a dead end.** The link in
   [host provisioning](host-setup.md#provisioning-sequence) points to
   `README.md#release-workflow`, which has no such heading. Point it to
   [the release guide](release-workflow.md). This is a safe small first fix.
3. **Publication has two independent outcomes.** Keep
   [release workflow](release-workflow.md) authoritative for catalog replacement,
   combined publication, release assets and permissions. Keep
   [workflow skill](../skills/pib-image-builder-workflow/SKILL.md) responsible for
   dispatch, monitoring and checking the requested final outcome. The
   [runner skill](../skills/pib-image-builder-runner/SKILL.md) repeats release
   verification and LAN details in its Build and release verification and Imager
   LAN service sections. Replace those details with links and retain only
   runner-specific prerequisites. Do not imply that exporting an existing
   release manifest changes the current LAN catalog.
4. **Validation needs distinct evidence.**
   [Portable validation](portable-builder-validation.md) lists automated checks;
   [disposable acceptance](portable-builder-acceptance.md) contains cold/warm
   and offline-fork procedures. Keep both linked, with
   [first boot](first-boot.md) owning physical readiness and recovery. The
   [portable implementation plan](portable-builder-and-shared-cache-plan.md)
   contains proposed work and acceptance gates, not current commands. Label it
   as a plan and transfer any still-unique current guidance before archiving.
5. **Installer parity has a useful separation.** Keep
   [recipe maintenance](maintaining-image-recipe.md) as the procedure and
   [installer parity](installer-parity.md) as the evidence and decisions.
   The [parity skill](../skills/pib-release-parity/SKILL.md) links to both.
   The parity document mixes the latest review with older detailed audits.
   Consider a short current decision summary and linked audit records after
   checking inbound anchors and preserving intentional differences.
6. **Plans dominate the document count.** The backlog is the current queue;
   the decision-review plan links several proposals that still need decisions.
   Keep unresolved plans available from the backlog or decision record.
   Results and proposed tests must stay distinguishable. The serialization
   results describe a past observation and cannot prove current concurrency.
   Retire or merge only after the owner confirms the remaining scope.

## Reader routes

| Workflow | Current route | Proposed route |
| --- | --- | --- |
| New host | README → deploy → host setup → portable setup | README → deploy → portable setup; link host checks for diagnostics |
| Build and publish | README → workflow skill or release guide → host setup for LAN | README → release guide; agent uses workflow skill, host guide only for service maintenance |
| Runner repair | README or runner skill → runner operations → host setup | Keep runner operations for service and job recovery, host setup for installed helpers |
| Offline first boot | README → first boot → device identity | Keep this route and link the validation guide only for test authors |
| Installer changes | AGENTS or parity skill → maintenance → parity and dependency policy | Keep the route; make latest review and historical evidence easy to distinguish |
| Portable acceptance | README → validation → disposable acceptance → portable setup and first boot | Keep automated, disposable-host and physical evidence separate |

## Proposed entry points and migration order

Keep README short, linking the human workflows and the agent entry points.
Keep AGENTS.md as repository-wide constraints. Keep runner setup, build and
release dispatch, and installer parity as separate skills because their
triggers and permissions differ. Skills should link to human procedures and
retain only agent sequencing, safety decisions and completion checks.

1. Fix the dead link and add explicit navigation to runner operations,
   first boot, parity and the backlog where useful. Verify all heading links.
2. Consolidate provisioning into portable setup and host maintenance into host
   setup. Shorten deploy without losing the first successful build and manifest
   walkthrough. Update runner-skill links and verify the clean-host route.
3. Deduplicate release and runner skill text against the release guide. Verify
   manual, tag and existing-image publication independently.
4. Review the plan inventory with maintainers. Merge completed plans into
   decision records or archive them only after preserving unique rationale,
   pending checks and inbound links. Keep active plans linked from the backlog.
5. Separate older parity evidence only if the resulting navigation is simpler.
   Recheck links, commands and scope after each change. No runtime change is
   needed for this proposal.

## File inventory

Audience, authority and disposition are based on the checked-out content.
A proposed archive is a maintainer decision and does not authorize deletion.

| File | Audience and kind | Authority or purpose | Disposition |
| --- | --- | --- | --- |
| `AGENTS.md` | Agent, constraints | Repository safety, tests and commit policy | Keep |
| `README.md` | Everyone, entry | Project overview and routes | Keep short |
| `KVM/README.md` | Operator, experiment | Experimental KVM setup and limits | Keep separate |
| `docs/architecture-image-build.md` | Maintainer, decision | Build route and alternatives | Keep |
| `docs/backlog.md` | Maintainer, queue | Open work and decisions | Keep concise; link active plans |
| `docs/build-optimization-plan.md` | Engineer, plan | Performance hypotheses and measurement gates | Keep until evaluation |
| `docs/builder-admission-plan.md` | Engineer, plan | Admission and deadline proposal | Review with sync plan |
| `docs/builder-backlog-decision-review-plan.md` | Maintainer, decision | Priorities and deferred work | Keep as decision record |
| `docs/builder-cancellation-plan.md` | Engineer, plan | Guarded cancellation proposal | Keep while open |
| `docs/builder-external-publisher-plan.md` | Engineer, plan | External publication contract | Keep while open |
| `docs/builder-serialization-checks-plan.md` | Engineer, plan | Contention test design | Retain pending checks; link results |
| `docs/builder-serialization-checks-results.md` | Engineer, record | Observed lock state and source review | Keep with plan |
| `docs/builder-trusted-recipe-sync-plan.md` | Engineer, plan | Protected upstream synchronization | Keep with admission dependencies |
| `docs/builder-worker-isolation-plan.md` | Infrastructure, plan | Privilege and network boundary | Keep while open |
| `docs/dependency-lifecycle-policy.md` | Maintainer, policy | Required, disabled and retired components | Keep canonical |
| `docs/deploy-builder.md` | Operator, guide | First deployment and first build | Shorten to walkthrough |
| `docs/device-identity.md` | Operator, reference | Per-device identity and access policy | Keep separate |
| `docs/documentation-structure-review-plan.md` | Maintainer, plan | Scope of this assessment | Retain as completed scope after review |
| `docs/documentation-structure-review.md` | Maintainer, assessment | Inventory and migration proposal | Keep until decisions recorded |
| `docs/first-boot.md` | Operator, guide | Readiness, progress and recovery | Keep canonical |
| `docs/host-setup.md` | Operator, guide | Host checks, helper refresh and recovery | Narrow to maintenance |
| `docs/installer-parity.md` | Maintainer, reference | Installer comparisons and evidence | Keep; consider separate older audits |
| `docs/maintaining-image-recipe.md` | Maintainer, guide | Installer review and recipe ownership | Keep canonical |
| `docs/portable-builder-acceptance.md` | Tester, procedure | Disposable host cold/warm and fork acceptance | Keep |
| `docs/portable-builder-and-shared-cache-plan.md` | Engineer, plan | Portable host implementation proposal | Extract remaining work; review for archive |
| `docs/portable-builder-validation.md` | Tester, guide | Automated checks and acceptance entry | Keep as validation index |
| `docs/portable-builder.md` | Operator, guide | Host settings, cache and migration | Keep canonical for provisioning |
| `docs/release-workflow.md` | Operator, guide | Build and publication contracts | Keep canonical |
| `docs/runner-operations.md` | Operator, guide | Runner registration and worker recovery | Keep canonical |
| `docs/test-fixture-naming-plan.md` | Engineer, plan | Test-only rename proposal | Keep until executed or superseded |
| `docs/worker-retention-scheduling-cancellation-checks-plan.md` | Tester, plan | Bounded worker checks | Keep with results and outstanding checks |
| `docs/worker-retention-scheduling-cancellation-checks-results.md` | Tester, record | Observed retention and scheduling | Keep with plan |
| `skills/pib-image-builder-runner/SKILL.md` | Agent, skill | Runner setup and recovery sequencing | Link shared release guidance |
| `skills/pib-image-builder-workflow/SKILL.md` | Agent, skill | Dispatch and publication verification | Keep agent-specific |
| `skills/pib-release-parity/SKILL.md` | Agent, skill | Upstream review sequencing | Keep agent-specific |

## Direct dependency map

Paths are repository-relative. Each row lists outgoing Markdown links from
the reviewed revision, excluding this assessment. A dash means no other
repository Markdown target. Links to scripts and external sources are omitted.

| Source | Links to |
| --- | --- |
| `AGENTS.md` | `docs/architecture-image-build.md`, `docs/host-setup.md`, `docs/installer-parity.md`, `docs/maintaining-image-recipe.md`, `skills/pib-image-builder-workflow/SKILL.md` |
| `KVM/README.md` | — |
| `README.md` | `KVM/README.md`, `docs/architecture-image-build.md`, `docs/backlog.md`, `docs/deploy-builder.md`, `docs/first-boot.md`, `docs/host-setup.md`, `docs/maintaining-image-recipe.md`, `docs/portable-builder-validation.md`, `docs/portable-builder.md`, `docs/release-workflow.md`, `docs/runner-operations.md`, `skills/pib-image-builder-runner/SKILL.md`, `skills/pib-image-builder-workflow/SKILL.md` |
| `docs/architecture-image-build.md` | `docs/device-identity.md`, `docs/installer-parity.md`, `docs/maintaining-image-recipe.md` |
| `docs/backlog.md` | `docs/dependency-lifecycle-policy.md`, `docs/installer-parity.md`, `docs/maintaining-image-recipe.md` |
| `docs/build-optimization-plan.md` | `docs/host-setup.md`, `docs/installer-parity.md`, `docs/portable-builder.md`, `docs/runner-operations.md` |
| `docs/builder-admission-plan.md` | — |
| `docs/builder-backlog-decision-review-plan.md` | `docs/builder-admission-plan.md`, `docs/builder-cancellation-plan.md`, `docs/builder-external-publisher-plan.md`, `docs/builder-trusted-recipe-sync-plan.md`, `docs/builder-worker-isolation-plan.md` |
| `docs/builder-cancellation-plan.md` | — |
| `docs/builder-external-publisher-plan.md` | — |
| `docs/builder-serialization-checks-plan.md` | `docs/backlog.md`, `docs/builder-serialization-checks-results.md`, `docs/worker-retention-scheduling-cancellation-checks-plan.md` |
| `docs/builder-serialization-checks-results.md` | `docs/builder-serialization-checks-plan.md` |
| `docs/builder-trusted-recipe-sync-plan.md` | `docs/builder-admission-plan.md` |
| `docs/builder-worker-isolation-plan.md` | `docs/builder-external-publisher-plan.md` |
| `docs/dependency-lifecycle-policy.md` | `docs/backlog.md` |
| `docs/deploy-builder.md` | `docs/host-setup.md`, `docs/portable-builder.md`, `docs/runner-operations.md`, `skills/pib-image-builder-workflow/SKILL.md` |
| `docs/device-identity.md` | — |
| `docs/documentation-structure-review-plan.md` | `docs/backlog.md` |
| `docs/first-boot.md` | `docs/device-identity.md`, `docs/installer-parity.md` |
| `docs/host-setup.md` | `README.md`, `docs/deploy-builder.md`, `docs/portable-builder.md` |
| `docs/installer-parity.md` | `docs/dependency-lifecycle-policy.md`, `docs/first-boot.md`, `docs/maintaining-image-recipe.md` |
| `docs/maintaining-image-recipe.md` | `docs/architecture-image-build.md`, `docs/backlog.md`, `docs/dependency-lifecycle-policy.md`, `docs/installer-parity.md`, `skills/pib-release-parity/SKILL.md` |
| `docs/portable-builder-acceptance.md` | `docs/portable-builder.md` |
| `docs/portable-builder-and-shared-cache-plan.md` | — |
| `docs/portable-builder-validation.md` | `docs/first-boot.md`, `docs/portable-builder-acceptance.md` |
| `docs/portable-builder.md` | — |
| `docs/release-workflow.md` | `docs/backlog.md`, `docs/dependency-lifecycle-policy.md`, `docs/host-setup.md`, `docs/runner-operations.md`, `skills/pib-image-builder-workflow/SKILL.md` |
| `docs/runner-operations.md` | — |
| `docs/test-fixture-naming-plan.md` | `docs/backlog.md` |
| `docs/worker-retention-scheduling-cancellation-checks-plan.md` | `docs/backlog.md`, `docs/worker-retention-scheduling-cancellation-checks-results.md` |
| `docs/worker-retention-scheduling-cancellation-checks-results.md` | — |
| `skills/pib-image-builder-runner/SKILL.md` | `docs/deploy-builder.md`, `docs/host-setup.md`, `docs/portable-builder.md` |
| `skills/pib-image-builder-workflow/SKILL.md` | `docs/host-setup.md`, `docs/portable-builder.md`, `docs/release-workflow.md` |
| `skills/pib-release-parity/SKILL.md` | `docs/installer-parity.md`, `docs/maintaining-image-recipe.md` |

### Entry points and reference checks

Not reached by following Markdown links from README (independent agent
entry points, plans and their records are expected here):

- `AGENTS.md` — no tracked non-Markdown path mention found
- `docs/build-optimization-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-admission-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-backlog-decision-review-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-cancellation-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-external-publisher-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-serialization-checks-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-serialization-checks-results.md` — no tracked non-Markdown path mention found
- `docs/builder-trusted-recipe-sync-plan.md` — no tracked non-Markdown path mention found
- `docs/builder-worker-isolation-plan.md` — no tracked non-Markdown path mention found
- `docs/documentation-structure-review-plan.md` — no tracked non-Markdown path mention found
- `docs/portable-builder-and-shared-cache-plan.md` — no tracked non-Markdown path mention found
- `docs/test-fixture-naming-plan.md` — no tracked non-Markdown path mention found
- `docs/worker-retention-scheduling-cancellation-checks-plan.md` — no tracked non-Markdown path mention found
- `docs/worker-retention-scheduling-cancellation-checks-results.md` — no tracked non-Markdown path mention found

The assessment itself is a review deliverable and is excluded from the
reachability count. Filename searches can miss dynamically constructed
references. Review the listed candidates before moving or deleting files.
