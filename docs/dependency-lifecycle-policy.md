# Dependency lifecycle policy

## Decision

Follow the selected upstream release and hardware variant. When a dependency is retired, omit its installation, data, services and readiness checks. Do not retain a legacy installation path solely to build older releases. Restore one only when an older release is an explicit supported requirement.

Avoid a speculative preflight for every package. Prefer the pinned upstream installer and Compose definitions for routine dependency management. Check the contracts the builder itself relies on, such as required outputs, pinned inputs and service readiness. Add a focused adapter or validation when a concrete incompatibility demonstrates the need. Unknown or contradictory states that affect a required builder contract should fail before expensive work.

This keeps the recipe small and avoids multiplying version-specific branches and checks. It also makes the support boundary explicit. Existing deployed images remain unchanged.

## Local Ollama and Qwen

A separate model and runtime increase image size and add download, storage,
permissions and startup requirements. Omit those components when the pinned
installer does not require them.

The current adapter requires the Modelfile to be absent and conservatively rejects a pinned installer that still mentions Ollama or qwen-fast. It records the installer hash and source commit in the build lock. This source check may also reject comments or unused code. Replace it with upstream component metadata when available. Image preflight checks that the retired runtime and service are absent. Releases requiring Ollama are currently unsupported.

## Architecture direction

Move toward a declarative, release-aware component contract. Prefer machine-readable metadata published by upstream. Where it is unavailable, isolate only the necessary upstream-specific discovery in tested adapters.

Resolve the selected release and variant into a build plan once, recording component states, dependencies and evidence in the immutable lock. Drive acquisition, installation and relevant readiness checks from that plan. Model required, disabled and retired components explicitly. Support legacy components only when a real supported release requires them.

This architecture remains planned work. See [the backlog](backlog.md) for scope and acceptance criteria.
