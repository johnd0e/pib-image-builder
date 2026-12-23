# External image publisher plan

## Decision for operator approval

Keep worker-hosted HTTP as the example. Add a configured publisher that returns the final, durable Imager download URL for each image. Select the production backend before implementing its adapter. A dedicated HTTPS object store or artifact service is preferable when the worker is moved off the corporate network. An existing sanctioned publication service is also viable if it supports durable direct downloads and scoped upload credentials.

The current workflow emits a base URL from the worker-hosted service and scripts/create-release-manifest.py constructs a fixed /v/<run>/<filename> path. Release upload publishes the prepared manifest, so changing only the base URL cannot support a publisher that chooses its own object path.

## Implementation

1. Refactor scripts/create-release-manifest.py to expose its existing candidate, metadata, hash and raw identity verification to an orchestration entry point. Validate the complete requested set before publishing any manifest. Define provider input as the verified file plus immutable run ID, variant, size and digest. Require one corresponding final URL per variant and reject missing, extra or duplicate results.
2. Add a provider dispatcher under scripts/ with a configured allowlist of implementations. Use the existing HTTP server publisher for the local adapter. Add the selected production adapter with provider-scoped credentials supplied outside source and logs. Require durable absolute HTTPS URLs for production, no embedded credentials or fragments, and a configured host. Check the provider's final object identity against the verified input before writing a manifest.
3. In .github/workflows/pib-image-builder.yml, replace the fixed base URL handoff with the verified per-image publication result. Keep upload failures out of manifest publication and release upload. Use immutable keys derived from run and variant, with an idempotent retry for identical data and a conflict if an existing object differs. If a batch upload only partially succeeds, leave the prior catalog valid and resume the same immutable batch.
4. Update docs/release-workflow.md and docs/deploy-builder.md. Document which system owns external retention and cleanup. Keep legacy LAN export readable using its existing configured adapter behavior.

## Tests and acceptance

Extend tests/test-e2-release-manifest.sh, tests/test-e2-image-http-publication.sh, tests/test-e2-release-publication.sh and tests/test-export-published-manifests.py. Use a fake provider with deliberately different URLs per variant, malformed result, partial failure, network error and idempotent retry. Verify no manifest is emitted on incomplete or unverified publication. In a separately approved staging environment, fetch the manifest and verify the referenced bytes from an Imager client network. Require provider owner, credential scope, externally reachable hostname and retention agreement before a production rollout.
