---
name: pib-release-parity
description: Compare a new PIB release's standard installer and Compose configuration with the locked image recipe, fix relevant gaps, and document intentional offline adaptations.
---

# PIB release parity

Follow [recipe maintenance](../../docs/maintaining-image-recipe.md) and use the
[installer parity](../../docs/installer-parity.md) as the decision record.

1. Perform this review for every new upstream version, even if no image has been
   built. Find the last documented installer comparison in the parity document.
   Resolve the current upstream main branches and latest release tags to commits.
   Compare against the last reviewed commits, not the last image build. If the
   requested build pins differ from main, review those exact pins as well and
   record the distinction. Confirm the relevant variants and Smart Chats profiles.
   Inspect pinned source even when local clones are on other revisions.
2. Start at the pinned backend's `setup/setup-pib.sh`. Trace the relevant install path
   through sourced and invoked helpers, Compose files and profiles, packages, units, and
   variant assets. Review the upstream delta against the previous pins and check the new
   release's required behavior against the actual locked Pifile, recipe helpers, and
   offline Compose overlay. Include changed assets, seed data and startup commands
   where they affect the image. Verify whether existing recipe paths already
   handle each change before making an adaptation.
3. Map each relevant change to acquisition, filesystem configuration, first boot, or the
   user's live session. Correct gaps in the owning recipe stage. Reuse pinned upstream
   functions and definition-only helpers for shared behavior where safe. Confirm their
   prerequisites and side effects before sourcing or invoking them. Keep
   network-dependent installation work in the build and defer operations that require
   live hardware, routes, or a desktop session. Preserve offline Compose startup from
   staged assets and images, with no pulls or builds on first boot.
4. Record the compared commits, intentional differences and their rationale, and
   unresolved gaps in the parity document. Update the reviewed baseline even
   when no recipe change is needed. Follow the [dependency lifecycle
   policy](../../docs/dependency-lifecycle-policy.md) for disabled or retired
   dependencies. Once both paths share a helper, check its contract and call sites when
   relevant instead of maintaining a parallel manual checklist. Add image-specific
   checks only for a demonstrated image-specific need.
5. Run the existing applicable repository checks and follow `AGENTS.md` for
   pre-publication validation. For a built candidate, record image preflight separately
   from physical acceptance. Make a new preparation when source pins change and fork a
   prepared run for recipe-only changes. Physical comparisons require operator
   authorization and disposable hardware with matched revisions, variant, and profile.
   Report exactly what passed and what remains unverified.
