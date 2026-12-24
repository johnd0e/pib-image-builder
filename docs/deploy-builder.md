# First deployment and build

Use this walkthrough to verify a new builder end to end. Make a trusted
checkout on a dedicated ARM64 build host and choose a version with matching
backend and Cerebra tags.

## Check and provision the host

Follow [portable host setup](portable-builder.md#host-setup) to select the
build account, verify the mounted storage and root PARTUUID, supply the
image public keys and run bootstrap. Expect `HOST_PREFLIGHT=PASS` before
bootstrap and `PIB_PORTABLE_BOOTSTRAP=PASS` after it. Start a fresh login as
the build account, set the image account password and complete the
[installed host checks](host-setup.md#verify-the-build-host).

## Build directly on the ARM64 host

As the build account, prepare and build one variant:

```bash
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib5edu
bash scripts/build-image.sh RUN_ID pib5edu
```

Replace `RUN_ID` with the ID from `PIB_IMAGE_INPUT_PREPARATION_PASS`. Check the
variant status for `result=PASS` and `preflight=PASS`, then run
`sha256sum --check` against the image checksum sidecar in
`data_root/candidate/RUN_ID`. See the
[worker recovery procedure](runner-operations.md#direct-worker-progress-and-recovery)
to follow a detached build or diagnose a failure.

Publish the passing candidate and open its versioned catalog from an
Imager 2.x workstation on the builder's LAN. The
[LAN publication procedure](release-workflow.md#publish-a-run-to-the-lan)
also shows how to generate a local `.rpi-imager-manifest` and verify its
direct download URL.

## First image through GitHub Actions

Register an additional runner if the repository has no matching runner on
this host. Run the [registration procedure](runner-operations.md#register-an-additional-runner)
as the configured build account. Verify the systemd service and the runner
name, online state and `pib-image-builder` label in GitHub. Review the
[build and publication permissions](release-workflow.md#publication-security)
before enabling workflow access to the host.

Dispatch from the default branch using the first-run example in
[manual builds](release-workflow.md#manual-builds). Wait for a successful
terminal result and inspect preparation, image preflight and LAN
publication in the job logs. From the LAN, verify the image URL and open
the versioned catalog in Imager. If a release upload was requested, verify
the actual release asset as well. See
[using the Imager manifest](release-workflow.md#use-the-imager-manifest)
for where to find each output.
