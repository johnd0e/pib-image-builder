# PIB Image Builder

Build reusable Raspberry Pi OS images for PIB robots from pinned software and
container images. GitHub Actions runs the build on a self-hosted ARM64 Linux
runner. The finished image installs the bundled PIB software offline on first boot.

## Set up with an agent

Open this repository on the build host and ask your agent to set up and verify
the runner using the [PIB image-builder runner skill](skills/pib-image-builder-runner/SKILL.md).
For manual setup, follow the [deployment guide](docs/deploy-builder.md).

## Build and install an image

1. Ask your agent to build the desired hardware variant using the
   [PIB image-builder workflow skill](skills/pib-image-builder-workflow/SKILL.md),
   or start it from **Actions → Test target image release workflow → Run workflow**.
2. In Raspberry Pi Imager 2.x on the builder's LAN, open the catalog URL from
   the workflow log. If a GitHub Release manifest was requested, download and
   open that asset instead. Select and flash the image for your robot.
3. Boot the robot and check progress and readiness in the
   [first-boot guide](docs/first-boot.md).

**Note:** The current publisher serves images from the build host on its LAN.
This is temporary. See the [publication backlog](docs/backlog.md#parameterize-image-publication-and-the-manifest-download-url).

## Repository checks

[Repository CI](.github/workflows/repository-ci.yml) runs automated tests on
pushes to main and pull requests. The separate [release workflow](.github/workflows/pib-image-builder.yml)
exercises the target release configuration with version tags or manual dispatch.

## Documentation

- [Build optimizations](docs/build-optimizations.md)
- [Optimization assessment](docs/build-optimization-assessment.md)
- [Optimization complexity review and retained measurements](docs/optimization-complexity-review.md)
- [Builds, releases and Imager publication](docs/release-workflow.md)
- [Host checks and maintenance](docs/host-setup.md) and [runner operations](docs/runner-operations.md)
- [Portable host and shared cache](docs/portable-builder.md) and [validation](docs/portable-builder-validation.md)
- [Image architecture](docs/architecture-image-build.md) and [recipe maintenance](docs/maintaining-image-recipe.md)

## License

[GNU Affero General Public License v3.0](LICENSE).

## Disposable KVM builds

The [experimental ARM64 KVM approach](KVM/README.md) is kept separately. Direct host builds remain the standard because KVM adds overhead.

For disposable image validation, use the [VM preparation skill](skills/pib-vm-prepare/SKILL.md) and [boot-test skill](skills/pib-vm-boot-test/SKILL.md).
