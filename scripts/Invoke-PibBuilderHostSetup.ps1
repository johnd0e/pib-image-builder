<#
.SYNOPSIS
Verify a pinned PIB builder checkout and optionally refresh its trusted helpers.
.DESCRIPTION
Uses the existing PIB SSH key and known_hosts_pib. Never accepts passwords.
PlanSpace only previews guarded recovery. OpenConsole opens an interactive
Windows PowerShell console for sudo and preserves the final output.
.EXAMPLE
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/Invoke-PibBuilderHostSetup.ps1 -HostName 192.168.220.170 -Checkout /home/pib/checkout -ExpectedCommit <full-commit> -ExpectedRootPartuuid 33b0dc54-02 -RefreshHelpers -PlanSpace -OpenConsole
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$HostName,
    [Parameter(Mandatory = $true)][string]$Checkout,
    [Parameter(Mandatory = $true)][string]$ExpectedCommit,
    [Parameter(Mandatory = $true)][string]$ExpectedRootPartuuid,
    [switch]$RefreshHelpers,
    [switch]$PlanSpace,
    [switch]$CleanupOldImages,
    [string]$KeepRunId,
    [switch]$OpenConsole,
    [ValidateRange(1, 1000)][int]$TargetFreeGiB = 100
)

$ErrorActionPreference = 'Stop'
if ($HostName -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*$') { throw 'Invalid host name.' }
if ($Checkout -notmatch '^/[A-Za-z0-9_./-]+$' -or $Checkout -match '(^|/)\.\.(/|$)') { throw 'Invalid absolute remote checkout path.' }
if ($ExpectedCommit -notmatch '^[a-fA-F0-9]{40}$') { throw 'ExpectedCommit must be a full Git commit ID.' }
if ($ExpectedRootPartuuid -notmatch '^[a-fA-F0-9]{4,}-[a-fA-F0-9-]+$') { throw 'Invalid root PARTUUID.' }

if ($CleanupOldImages -and $KeepRunId -notmatch '^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$') {
    throw 'CleanupOldImages requires a valid KeepRunId.'
}

if ($OpenConsole) {
    $scriptPath = $PSCommandPath.Replace("'", "''")
    $command = "& '$scriptPath' -HostName '$HostName' -Checkout '$Checkout' -ExpectedCommit '$ExpectedCommit' -ExpectedRootPartuuid '$ExpectedRootPartuuid' -TargetFreeGiB $TargetFreeGiB"
    if ($RefreshHelpers) { $command += ' -RefreshHelpers' }
    if ($PlanSpace) { $command += ' -PlanSpace' }
    if ($CleanupOldImages) { $command += " -CleanupOldImages -KeepRunId '$KeepRunId'" }
    $wrapper = "try { $command } catch { Write-Host `$_ -ForegroundColor Red } finally { Read-Host 'Press Enter to close' }"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($wrapper))
    Start-Process powershell.exe -WindowStyle Normal -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encoded)
    return
}

$sshDirectory = Join-Path $env:USERPROFILE '.ssh'
$identity = Join-Path $sshDirectory 'id_ed25519_pib'
$knownHosts = Join-Path $sshDirectory 'known_hosts_pib'
if (!(Test-Path -LiteralPath $identity -PathType Leaf) -or !(Test-Path -LiteralPath $knownHosts -PathType Leaf)) {
    throw 'The PIB SSH identity and known_hosts_pib must already exist.'
}
& ssh-keygen.exe -F $HostName -f $knownHosts | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'No pinned host key exists for this host. Bootstrap SSH through the PIB key setup helper first.' }

# OpenSSH expands ~ itself. No nested command-line quotes are needed for the
# Windows profile path, which may contain spaces in either PowerShell version.
$config = [IO.Path]::GetTempFileName()
try {
    $content = @"
Host pib-builder
    HostName $HostName
    User pib
    IdentityFile ~/.ssh/id_ed25519_pib
    UserKnownHostsFile ~/.ssh/known_hosts_pib
    GlobalKnownHostsFile none
    StrictHostKeyChecking yes
    BatchMode yes
    ConnectTimeout 10
    IdentitiesOnly yes
"@
    [IO.File]::WriteAllText($config, $content, (New-Object Text.UTF8Encoding($false)))
    $check = "set -e; git -C $Checkout rev-parse HEAD | grep -Fx $($ExpectedCommit.ToLowerInvariant()); " +
        "git -C $Checkout diff --quiet; git -C $Checkout diff --cached --quiet; " +
        "findmnt -nro SOURCE / | grep -Fx /dev/nvme0n1p2; lsblk -nro PARTUUID /dev/nvme0n1p2 | grep -Fx $($ExpectedRootPartuuid.ToLowerInvariant()); echo PIB_BUILDER_PREFLIGHT=PASS"
    & ssh.exe -F $config pib-builder $check
    if ($LASTEXITCODE -ne 0) { throw "Builder preflight failed (SSH exit $LASTEXITCODE)." }

    $steps = @()
    if ($RefreshHelpers) {
        $steps += "sudo -n bash $Checkout/scripts/update-pib-image-builder-helpers.sh --expected-root-partuuid $ExpectedRootPartuuid"
        $steps += "bash $Checkout/scripts/check-trusted-recipe.sh"
    }
    if ($PlanSpace) {
        $bytes = [long]$TargetFreeGiB * 1073741824
        $steps += "sudo -n bash $Checkout/scripts/recover-build-host-space.sh --expected-root-partuuid $ExpectedRootPartuuid --target-free-bytes $bytes > $Checkout/space-plan.log 2>&1 || { cat $Checkout/space-plan.log; exit 1; }; cat $Checkout/space-plan.log"
    }
    if ($CleanupOldImages) {
        $cleanup = "python3 $Checkout/scripts/cleanup-obsolete-builds.py --keep-run-id $KeepRunId --expected-root-partuuid $ExpectedRootPartuuid"
        $steps += "sudo -n $cleanup; sudo -n $cleanup --apply"
    }
    if ($steps.Count -gt 0) {
        $command = 'set -e; echo PIB_BUILDER_SUDO; sudo -v; ' + ($steps -join '; ') + '; echo PIB_BUILDER_STEPS=PASS'
        & ssh.exe -tt -F $config pib-builder $command
        if ($LASTEXITCODE -ne 0) { throw "Builder maintenance failed (SSH exit $LASTEXITCODE)." }
    }
} finally {
    Remove-Item -LiteralPath $config -Force -ErrorAction SilentlyContinue
}

