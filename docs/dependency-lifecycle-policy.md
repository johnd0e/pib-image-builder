# Dependency lifecycle policy

## Decision

Follow the selected upstream release and hardware variant. When a dependency is retired, omit its installation, data, services and readiness checks. Do not retain a legacy installation path solely to build older releases. Restore one only when an older release is an explicit supported requirement.

Avoid a speculative preflight for every package. Prefer the pinned upstream installer and Compose definitions for routine dependency management. Check the contracts the builder itself relies on, such as required outputs, pinned inputs and service readiness. Add a focused adapter or validation when a concrete incompatibility demonstrates the need. Unknown or contradictory states that affect a required builder contract should fail before expensive work.

This keeps the recipe small and avoids multiplying version-specific branches and checks. It also makes the support boundary explicit. Existing deployed images remain unchanged.

## Ollama as the first application

The verified v0.7.21 and v0.7.22 upstream fresh installers retired local Ollama/Qwen and no longer supply its Modelfile. The previous builder retained a separately pinned runtime, model downloads, filesystem permissions, service ordering and first-boot checks. We removed that legacy installation path because it added failure modes without serving the current releases.

The current adapter checks the pinned backend's retirement evidence and absence of the Modelfile, recording the source commit and evidence hash in the build lock. Image preflight checks that the retired runtime and service are absent. Older releases requiring Ollama are currently unsupported.

## Architecture direction

Move toward a declarative, release-aware component contract. Prefer machine-readable metadata published by upstream. Where it is unavailable, isolate only the necessary upstream-specific discovery in tested adapters.

Resolve the selected release and variant into a build plan once, recording component states, dependencies and evidence in the immutable lock. Drive acquisition, installation and relevant readiness checks from that plan. Model required, disabled and retired components explicitly. Support legacy components only when a real supported release requires them.

This architecture remains planned work. See [the backlog](backlog.md) for scope and acceptance criteria.
