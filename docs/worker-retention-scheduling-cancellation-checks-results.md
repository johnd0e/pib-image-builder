# Worker retention, scheduling and cancellation check results

## Scope

Read-only observations on the dedicated ARM64 builder at 2026-12-23 23:09–23:10 UTC. The pinned SSH connection verified host `pib`, `aarch64`, root `/dev/nvme0n1p2` (ext4), PARTUUID `33b0dc54-02`. Source checkout `15c9da5`. No production cache, build or runner was modified. A separate, nonprivileged temporary fixture on the same filesystem was created and removed as described below.

## Storage and retention

`findmnt -T`, `df -B1` and the selected path settings in `/etc/pib-image-builder/host.json` showed stage, cache and data all on the root ext4 filesystem. Available space was 250452578304 bytes. Configured retention was 30 days, 20 GiB maximum cache, 110 GiB free-space target and 7 days for partials. These are configuration values, not proof of automatic cleanup under pressure.

A bounded `stat` / `find -xdev -mindepth 1 -maxdepth 1` sample showed cache objects and retained run directories on device 66306. Sampling was limited to 25 entries per directory; it cannot establish complete cache size or last use. No production prune or preview was run.

The cache program on the worker matched checkout SHA-256 `e83ec239debdb32aa8e24dc5e60e576e8415335cf5ead3a59a8b7b11ccdc0799`. A unique directory under the build user's home on the verified filesystem held two independent 64 MiB random-data fixtures. Each used the actual cache CLI with a fixture-only root:

```bash
python3 "$tool" --root "$fixture/cache" put "$digest" "$source" --size 67108864
python3 "$tool" --root "$fixture/cache" prune --max-size-bytes 0
python3 "$tool" --root "$fixture/cache" prune --max-size-bytes 0 --apply
```

The source was unlinked before pruning. In the shared case a retained hard link was created first. File and directory identity, `df -B1`, preview output and retained digest were checked.

| Case | Estimated reclaim | Observed free-space delta | Result |
| --- | ---: | ---: | --- |
| Unshared, one link | 67112960 B | 67117056 B | Cache object removed |
| Shared, two links | 0 B | 4096 B | Retained link and digest intact |

Preview left the object intact in both cases. Free-space counters describe the whole filesystem and may include unrelated metadata or activity. The shared payload remained allocated. The temporary directory was removed with an ownership and containment guard; the command exited 0.

## Scheduling and cancellation

Read-only `gh run list -R johnd0e/pib-image-builder -w pib-image-builder.yml --limit 30` and `gh api repos/johnd0e/pib-image-builder/actions/runs/ID/jobs?per_page=100` supplied the latest attempts' job timestamps. Of 30 runs, none had a cancelled conclusion. The 60 prepare/build job intervals showed no cross-run overlap of prepare and build on the same named runner. This does not prove that worker phases never overlap or that queue fairness is guaranteed.

For run 51406746719, attempt 1, preparation took 325 s, build 1357 s and the job-to-job gap was 2 s. Runs 50942048813 and 50942040331 had gaps of 1218 s and 313 s respectively. Job gaps can include scheduling and dependency delays. Historical worker locks and resource peaks were not measured.

The live `systemctl list-units` snapshot showed two active runner services and no matching preparation/build unit. `lslocks -o COMMAND,PID,TYPE,MODE,PATH --notruncate` showed no stage/build lock at that instant. No cancellation was issued. A snapshot cannot establish behavior during active work.

## Earlier remaining checks

Cache pressure, hard-link, partial and rendered-hook checks were completed in the later sections below. Scheduling and cancellation remain open.

Use a separately authorized disposable runner and lab repository for queued/running cancellation, interleaved jobs, worker shutdown, lock release, retries and memory peaks. Compare actual queue policies on the same workload. Verify retention under real pressure and active/partial entries in an isolated filesystem. The small fixture establishes only the tested unshared and hard-linked object behavior.

## Checkout evidence review at `ff0ccf9`

The recorded shared and unshared ext4 comparison already answers the narrow hard-link reclamation question. The Actions history contains no cancelled outcomes or observed cross-run overlap on a named runner. A 1,218-second preparation-to-build job gap cannot establish its cause. No new history, filesystem measurement or worker observation was collected in this pass.

In `recipe/pib_download_cache.py`, object eviction and partial cleanup take nonblocking per-entry locks and skip busy or untracked entries. The image partial path additionally checks the directory contents and their latest modification time. The eviction code measures free space again after each applied deletion. `rg -l 'SKIP_BUSY|WOULD_DELETE_IMAGE_PARTIAL|CACHE_SPACE_TARGET_UNMET' tests` found no literal assertions for these markers. Indirect coverage is possible. Busy objects, stale partials and measured pressure-driven eviction remain pending on a disposable filesystem. Scheduler interleaving, cancellation and detached-worker reconciliation still require an authorized isolated lab runner.

## Isolated cache pressure experiment, 2026-12-24

The current cache CLI ran on the ARM64 worker inside a private mount namespace
with a temporary 160 MiB ext4 filesystem. The cache root was on that filesystem
only. Four 12 MiB objects and one 12 MiB tree were created. Their last-use
timestamps were set to control eviction order. The oldest object was held
under its real cache lock. The target was 22 MiB above initial available space.

Preview preserved all entries. Apply skipped the locked object, removed the
next oldest object and tree, and retained the remaining older and recent
objects after reaching the target. The locked and recent object hashes matched.
Available space rose from 85,118,976 to 110,287,872 bytes, exceeding the
108,187,648-byte target. The observed reclaim was 25,168,896 bytes.

The temporary filesystem was unmounted and removed. The production cache was
untouched. This verifies target-based eviction and busy-object protection.
Stale partial cleanup and cancellation of active workers remain separate checks.

## Cache partials and preparation hook, 2026-12-24

At `f26e755`, the ARM64 worker ran `python3 tests/test-portable-builder.py CacheTests`
with TMPDIR in a private directory on the root ext4 filesystem. All 13 tests
passed. The cache implementation, host renderer, preparation source and test
file matched the checkout hashes after LF normalization.

A separate CLI fixture in that directory covered fresh, stale and locked
ordinary and image partials. Preview preserved all entries. Apply deleted the
stale entries and reported SKIP_BUSY for both locked entries. Fresh entries
remained. No production cache paths were used.

The preparation source was rendered with the installed host's cache policy
and a private cache root. The generated prune command was executed with a
private stage directory. It removed an aged object and stale partials and kept
the recent object. The policy was 30 days, 20 GiB, a 110 GiB free-space target
and 7 days for partials. Free space was already above the target. This checks
the generated hook, not a complete image preparation run. The temporary
directory was removed.
