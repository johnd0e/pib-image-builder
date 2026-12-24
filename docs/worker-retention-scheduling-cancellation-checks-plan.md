# Worker Retention, Scheduling, and Cancellation Verification Plan

Cache eviction, hard links, partials and the rendered hook are verified. See [results](worker-retention-scheduling-cancellation-checks-results.md#cache-partials-and-preparation-hook-2026-12-24). Section 4 remains open. See [experiment status](experiment-status.md).

This plan gathers evidence for [the operational backlog assessment](backlog.md#assess-long-running-operation-cache-retention-and-build-cancellation). Run the live-worker and historical checks first. Run the destructive or lifecycle cases only on a separately authorized disposable runner. Save the evidence in a local report with UTC timestamps, checkout SHA, installed helper hashes, command outcomes and scope.

See the [check results](worker-retention-scheduling-cancellation-checks-results.md) for the completed live snapshot, history review and isolated 64 MiB cache fixtures. The remaining controlled cases below are pending.

## 1. Observe the existing worker without taking locks

From Windows, use an existing PIB key and host pin. Review configured address and expected root PARTUUID against the operator-confirmed builder. Stop on a missing or changed pin, active PIB SSH bootstrap lock, failed identity check, or unexpected mount. Do not repair access during this check.

```powershell
$sshDir = Join-Path $env:USERPROFILE '.ssh'
$hostAddress = '192.168.220.170'
$knownHosts = Join-Path $sshDir 'known_hosts_pib'
if (Test-Path -LiteralPath (Join-Path $sshDir 'known_hosts_pib.lock')) {
    throw 'PIB SSH setup is active'
}
ssh-keygen.exe -F $hostAddress -f $knownHosts *> $null
if ($LASTEXITCODE -ne 0) { throw 'Existing host pin required' }
$sshOptions = @('-T', '-o', 'UserKnownHostsFile=~/.ssh/known_hosts_pib',
    '-o', 'GlobalKnownHostsFile=none', '-o', 'StrictHostKeyChecking=yes',
    '-o', 'UpdateHostKeys=no', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
    '-o', 'ConnectTimeout=8', '-i', (Join-Path $sshDir 'id_ed25519_pib'))
$identity = 'hostname; uname -m; findmnt -nro SOURCE,FSTYPE /; lsblk -nro PARTUUID /dev/nvme0n1p2'
ssh.exe @sshOptions "pib@$hostAddress" $identity
if ($LASTEXITCODE -ne 0) { throw 'SSH or target probe failed' }
```

On the verified worker, send the following as a remote shell command over the same pinned SSH connection. Use a single bounded snapshot and capture stdout locally.

```bash
set -eu
date -u -Is
systemctl list-units --all --type=service --no-pager --no-legend \
  'actions.runner.*.service' 'pib-e2-prepare-gh-*.service' 'pib-e2-build-*.service'
cat /proc/locks
free -b
grep -E '"(stage_root|cache_root|data_root|stage_device|cache_device|data_device|max_age_days|max_size_bytes|target_free_bytes|partial_age_days)"' \
  /etc/pib-image-builder/host.json
for path in /home/pib/e2-stage /home/pib/e2-stage/cache/downloads /var/lib/pib-image-build/e2; do
  findmnt -T "$path" -nro TARGET,SOURCE,FSTYPE
  df -B1 --output=source,size,used,avail,target "$path"
done
```

Use the paths reported by settings if they differ from the example. Expect identity `pib`, ARM64, and PARTUUID `33b0dc54-02` for the currently documented target. Record settings as configured values. Establish the common or separate filesystem from the actual mount IDs. An empty matching unit list or absent visible lock is a point-in-time observation. Permission limits, finished units collected by systemd, and other running jobs limit what it proves. If a builder job is active, end this worker snapshot here.

If the worker appears idle, sample cache and retained-run metadata within a five-second limit per directory. Inspect ownership and type first, and skip unreadable directories.

```bash
cache=/home/pib/e2-stage/cache/downloads
stage=/home/pib/e2-stage
data=/var/lib/pib-image-build/e2
for path in "$cache" "$cache/objects/sha256" "$cache/partial" "$stage/runs" "$data/runs" "$data/candidate"; do
  [ -d "$path" ] && [ ! -L "$path" ] || continue
  stat -c '%F %a %U:%G %n' -- "$path"
  timeout 5s find "$path" -xdev -mindepth 1 -maxdepth 1 \
    -printf '%y dev=%D inode=%i links=%n bytes=%s blocks=%b mtime=%T@ %p\n' | head -n 25
done
```

An object with multiple links may lose a cache directory entry without freeing its blocks. A selected retained-run input and cache object with the same device and inode prove a shared hard link. Compare them with `stat -c '%d %i %h %s %b %n' -- "$cache_object" "$retained_input"` after selecting exact paths from the sample. Record partial-file age and retained-run presence. Treat this as a sample. Avoid recursive size walks, hashing images, opening Docker, and invoking even preview-prune modes on the live worker, because prune acquires per-entry locks. Actual reclaimed space must be demonstrated separately.

## 2. Compare time and recovery using existing Actions history

Use existing API read permissions and no dispatch. Keep run history and worker metadata separate.

```bash
repo=johnd0e/pib-image-builder
gh run list -R "$repo" -w pib-image-builder.yml --limit 30 \
  --json databaseId,event,status,conclusion,createdAt,startedAt,updatedAt,headSha
gh run view "$run_id" -R "$repo" --json databaseId,attempt,event,status,conclusion,createdAt,startedAt,jobs,url
gh api "repos/$repo/actions/runs/$run_id/attempts/$attempt/jobs" --paginate \
  --jq '.jobs[] | {id,name,status,conclusion,created_at,started_at,completed_at,runner_name}'
```

Use successful, failed and cancelled runs if present and match runner names and attempts. Compute job durations from start/completion and preparation-to-build delay from preparation completion to build start. Treat run creation-to-first-job start as a separate elapsed interval that can include validation. Compare ordering by run creation and job start and record at least one actual interleaving if available. Use prior local resource or cache logs only when already available and tied to the same attempt. A fresh SSH sample cannot establish past cache reuse, fairness, disk peaks, or memory pressure. If access or history is missing, record the missing evidence and continue with the isolated design.

## 3. Verify eviction and space recovery on a disposable ext4 filesystem

Use a distinct disposable Linux guest with an expendable ext4 mount and no live builder mounts, hard links to live data, or production runner credentials. Confirm `findmnt -T "$PIB_TEST_SCRATCH" -nro TARGET,SOURCE,FSTYPE` returns the operator-approved lab mount before running anything. From the checkout root run `python3 tests/test-portable-builder.py` with `TMPDIR` set to that lab mount. Existing cases cover busy entries, hard links, short/old partials, eviction policy and an offline fork after eviction. Record unit-test baseline and whether Linux-only cases actually ran.

Measure an unshared cache object and a retained hard-linked object separately. In a fresh dedicated subdirectory under the lab mount, prepare each cache entry through the real `put` command, then release the original source for the unshared case; create a retained run link for the shared case. For each case record `stat -c '%d %i %h %s %b %n'`, `df -B1 --output=avail` and the command output before/after. Prepare the payload in the lab only, using allocated non-sparse data, and select a cache policy that makes only the test entry eligible.

```bash
test -n "$PIB_TEST_SCRATCH" && test -d "$PIB_TEST_SCRATCH"
findmnt -T "$PIB_TEST_SCRATCH" -nro TARGET,SOURCE,FSTYPE
fixture=$(mktemp -d "$PIB_TEST_SCRATCH/pib-cache-check.XXXXXX")
dd if=/dev/urandom of="$fixture/source" bs=1M count=64 status=none conv=fsync
digest=$(sha256sum "$fixture/source" | cut -d' ' -f1)
cache="$fixture/cache"
python3 recipe/pib_download_cache.py --root "$cache" put "$digest" "$fixture/source" --size 67108864
stat -c '%F %d %i %h %s %b %n' -- "$fixture/source" "$cache/objects/sha256/$digest"
# Run twice with fresh fixtures. For the shared run keep this hard link.
# ln -- "$cache/objects/sha256/$digest" "$fixture/retained-input"
unlink "$fixture/source"
sync -f "$fixture"
df -B1 --output=avail "$fixture"
python3 recipe/pib_download_cache.py --root "$cache" prune --max-size-bytes 0
python3 recipe/pib_download_cache.py --root "$cache" prune --max-size-bytes 0 --apply
sync -f "$fixture"
df -B1 --output=avail "$fixture"
```

If the tracked cache implementation uses a different object path, resolve it from `Cache.__init__` at the pinned revision before running. Verify `WOULD_DELETE` leaves files intact. Expect near one payload's worth of data blocks back for the unshared case, with filesystem metadata overhead recorded. Expect zero payload blocks back and intact content for the retained-link case. The tests cover busy ordinary and image partials. For a live lab measurement, create both forms as the fixture tests do and record age/locked behavior before and after the targeted test apply. Capture a second `df` after the entire combined pruning command because its `CACHE_FREE_BYTES` line can precede partial cleanup. Stop on containment, mount, ownership or inode mismatch. Lab cleanup can use disposal of the guest.

## 4. Exercise interleaving and cancellation on a disposable Actions runner

Require a lab repository plus a distinct labelled ARM64 runner on the expendable guest, independent of production runner registration, storage, network publication and release. A reviewed lab workflow should preserve the existing prepare/build job structure and observer/worker paths while using bounded synthetic workers in lab artifacts and never producing images or releases. Give test cases unique IDs. Retain the same immutable and Actions run identifiers on retry when testing reattachment.

- Submit fixture A, wait until the preparation phase is active, then submit B and C via the lab workflow. Capture each job timestamp and worker interval as in step 2. Repeat the same arrival order for the per-job and proposed full-workflow scheduling designs once both exist in the lab. Capture queued items that are replaced or lost, work overlap, completion order, max waiting time and per-run wait. Use worker-local `systemctl show "$unit" -p MemoryCurrent -p MemoryPeak -p CPUUsageNSec` and the job's operation counters as measurements. Synthetic cases establish queue and lock behavior. They do not measure real image build throughput.
- Use `gh run view "$id" -R "$lab_repo" --json status,conclusion,jobs,url` to confirm that the selected lab run is queued and has no corresponding unit. Cancel one queued lab case via GitHub UI and one via `gh run cancel "$id" -R "$lab_repo"`; verify conclusion `cancelled` and no unit, markers or locks for that run. Repeat on separate running cases in both phases. If testing the API separately, use `gh api -X POST "repos/$lab_repo/actions/runs/$id/cancel"` with a fresh lab run.
- For running cases, sample `systemctl show "$unit" -p ActiveState -p SubState -p MainPID -p Result -p RuntimeMaxUSec`, `journalctl -u "$unit" --no-pager -n 100`, and lab marker/storage metadata before cancellation, after GitHub reaches terminal state and after worker exit. A detached worker can outlive its observer. If it persists, record the result before attempting guarded cancellation of only that lab worker. For a build use the installed helper's `cancel "$run_id"` after verifying that run ID and start marker. For a preparation use a lab administrator's `systemctl stop "$unit"` for only the verified lab unit. Once stopped, probe actual lab lock ownership and classify the state from the exit/start markers. Run the same-attempt recovery path only when the status permits it. Use a new run for terminal worker failure as described in the runner guide.
- Abort if any lab job targets a production label or resource, any unrelated work is seen, a worker ID is ambiguous, or a detached job exceeds the agreed case budget. Preserve lab records before cleanup.

**Decision gate** — Report live observations, controlled outcomes and unavailable evidence separately. The retention result must compare configured policy with observed ext4 reclamation and demonstrate retained and active input safety. Decide about scheduling only after comparing both queue models. Record observer versus worker cancellation and recovery separately for each phase. Production rollout and a detailed implementation plan follow review of these findings.
