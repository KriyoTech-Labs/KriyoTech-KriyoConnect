param([Parameter(Mandatory=$true)][string]$Manifest)
$ErrorActionPreference = 'Stop'
$platformAllowedRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../.dev-runtime'))
$platformManifestPath = [System.IO.Path]::GetFullPath($Manifest)
if (-not $platformManifestPath.StartsWith($platformAllowedRoot + [System.IO.Path]::DirectorySeparatorChar)) { throw 'Manifest must be inside this workspace runtime directory.' }
$platformRunFolder = Split-Path (Split-Path $platformManifestPath -Parent) -Leaf
if ($platformRunFolder -notmatch '^platform-postgres-([a-f0-9]{32})$' -or (Split-Path $platformManifestPath -Leaf) -ne 'connection.json') { throw 'Not a disposable PostgreSQL manifest.' }
$platformToken = $Matches[1]
$platformData = Get-Content -LiteralPath $platformManifestPath -Raw | ConvertFrom-Json
$platformExpectedContainer = 'codex-platform-pg-' + $platformToken
if ($platformData.purpose -ne 'isolated-platform-tests' -or $platformData.container -ne $platformExpectedContainer) { throw 'Disposable container identity does not match.' }
$platformLabel = & docker inspect --format '{{index .Config.Labels "codex.platform.disposable"}}' $platformExpectedContainer
if ($LASTEXITCODE -ne 0 -or $platformLabel.Trim() -ne 'true') { throw 'The target does not have the expected disposable-test label.' }
& docker stop --time 5 $platformExpectedContainer
if ($LASTEXITCODE -ne 0) { throw 'The disposable container could not be stopped.' }
