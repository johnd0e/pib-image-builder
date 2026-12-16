# Ollama support decision

## Decision

The image builder supports upstream releases that have retired the local Ollama/Qwen installation. Starting with the verified v0.7.21 and v0.7.22 sources, the upstream fresh installer no longer installs Ollama or supplies its Modelfile. The builder follows that behavior and does not download the runtime or model, enable its service, or require it at first boot.

We removed the legacy installation path because maintaining it added a separately pinned runtime, model downloads, filesystem permissions, service ordering and first-boot checks. Those paths increased the number of ways an image build could fail. Existing deployed images are unaffected. Building an older release that requires Ollama is no longer supported until support is deliberately restored.

## How the builder detects the decision

The acquisition adapter checks the pinned backend checkout for the upstream retirement test and the absence of the Modelfile. It records the source commit and evidence hash in the build lock. Unknown or contradictory states fail before expensive preparation. The image preflight verifies that the retired runtime and service are absent.

This is a narrow guard for an upstream change that previously broke the build. Avoid adding a separate speculative preflight for every dependency. Prefer the pinned upstream installer and Compose definitions as the source of truth. Add a focused adapter when a concrete incompatibility requires one.

## Future work

A general release-aware component contract could drive acquisition and verification when upstream publishes reliable component metadata. Track that work in [the backlog](backlog.md). Reintroduce a legacy path only if support for an older release becomes an explicit requirement, with tests for both policies.
