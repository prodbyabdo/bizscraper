# Pull status + new exports from the server to this laptop (over SSH; nothing goes to third parties).
#   .\scripts\pull_results.ps1 -Server user@host [-RemoteDir ~/bizscraper]
# Existing local files are never overwritten (sent files stay as they are).
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [string]$RemoteDir = "~/bizscraper"
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$local = Join-Path $root "data\from_server"
New-Item -ItemType Directory -Force (Join-Path $local "exports") | Out-Null

# 1. refresh the status report on the server, then copy it down
ssh $Server "cd $RemoteDir && docker compose run --rm --entrypoint python worker report.py > /dev/null"
scp "${Server}:$RemoteDir/data/reports/status.md" (Join-Path $local "status.md")
Get-Content (Join-Path $local "status.md")

# 2. copy exports this laptop doesn't have yet
$remote = ssh $Server "ls -1 $RemoteDir/data/exports/*.xlsx 2>/dev/null"
foreach ($f in $remote) {
    $name = Split-Path $f -Leaf
    $dest = Join-Path $local "exports\$name"
    if (-not (Test-Path $dest)) {
        scp "${Server}:$f" $dest
        Write-Host "new: $name"
    }
}
