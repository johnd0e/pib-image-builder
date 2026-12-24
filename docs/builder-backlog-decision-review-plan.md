# Builder backlog decision review

Status and subsequent evidence are tracked in [experiment status](experiment-status.md). The decisions below retain their original review context.

Reviewed against checkout d11bc99. This document records proposed priorities and remaining choices. It authorizes no worker changes.

| Backlog item | Disposition and decision |
| --- | --- |
| Serialize builder operations | First implementation. Replace ordinary contention caps with real job budgets and integrate staging with admission. Keep independent jobs and current immutable input behavior. [Admission plan](builder-admission-plan.md) |
| Retention, scheduling and cancellation | Keep current retention policies and per-job scheduling until a real space incident or unacceptable queue behavior provides a target. Use explicit guarded cancellation for detached workers if approved. Cache link behavior was measured. Pressure cleanup and deliberate cancellation remain unverified. [Cancellation plan](builder-cancellation-plan.md) |
| Separate builder administration | Assess a tightly controlled native service first. Compare the experimental ARM64 VM if the native boundary proves unsafe or too costly to maintain. Choose on isolation and operating cost. [Isolation plan](builder-worker-isolation-plan.md) |
| Trusted recipe updates | The fixed protected main policy is already decided. Implement after a real admission boundary and enable on the active worker after privilege separation. [Synchronization plan](builder-trusted-recipe-sync-plan.md) |
| Parameterize publication | Prioritize when production chooses a download endpoint or network isolation needs it. Return final per-image URLs. [Publisher plan](builder-external-publisher-plan.md) |
| Isolated worker network | Owner-blocked until a network placement, permitted destinations and publication path are agreed. Network acceptance is in the isolation plan. Current KVM user networking alone does not establish this boundary. |
| Release capability discovery | The existing lock, Ollama retirement adapter and image preflight serve today's concrete case. Add another adapter or expand the lock on the next identified upstream contract break or published metadata. Follow the dependency lifecycle policy. |
| Shared installer and image recipe | The workflow map and parity audit already identify the boundaries. Defer a shared library. Select one proven drift or duplicated change with an upstream owner before defining a versioned offline-compatible helper. |
| First-boot display reuse | First boot already has display and resilience fixtures. Defer until a named operation and owner need on-device feedback and can supply actual progress status. |
| Shared Docker recovery | Defer broad daemon maintenance. Prefer reflash for disposable initial install where feasible and retain the conservative stop for ambiguous references. Reconsider after an incident with a meaningful restore cost or recurring pinned/stable-tag interruption. The current repository cannot establish that update or repair workflows need the mechanism. |
| ARM64 builds on x86 | Defer until lack of native ARM64 capacity is a real constraint. Existing KVM work targets native ARM64. A cross-architecture trial should estimate whole-build emulation cost, disk use and offline acceptance when a target host is selected. |
| Documentation structure | Existing review plan covers the inventory. Lower priority than fixing operator-facing workflow contracts. Make a concrete navigation change when a frequently used procedure has conflicting owners or a demonstrable dead end. |
| Redundant names | Existing test fixture naming plan covers a limited rename. Defer installed path, service and lock names until a real migration justifies compatibility risk. Renaming compatibility identifiers brings little operational gain. |

## Why earlier checks changed little

Idle lock and service snapshots establish state at one instant. The installed helper digest had no trusted comparison. History contained no cancelled run and no observed same-runner cross-run overlap, so it cannot establish cancellation or fairness. One preparation-to-build delay of 1,218 seconds is worth noticing but Actions job timestamps cannot attribute its cause. The ext4 fixture did answer one bounded question. Deleting a cache entry reclaimed almost the full unshared payload while a retained hard link kept its data blocks. That result supports continued accounting for retained inputs and does not motivate another generic storage exercise.

The configured 600-second cap and detached-worker lifecycle follow directly from the source. Use isolated fixtures to validate the proposed behavior and reserve the disposable Actions host for outcomes those fixtures cannot establish. No production retest is a prerequisite for the admission and cancellation decisions.
