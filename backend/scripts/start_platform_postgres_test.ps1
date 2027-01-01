$ErrorActionPreference = 'Stop'
$platformRunToken = [guid]::NewGuid().ToString('N')
$platformContainer = 'codex-platform-pg-' + $platformRunToken
$platformDatabase = 'platform_test_' + $platformRunToken.Substring(0, 12)
$platformPassword = [guid]::NewGuid().ToString('N')
$platformAllowedRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../.dev-runtime'))
$platformRuntimeRoot = [System.IO.Path]::GetFullPath((Join-Path $platformAllowedRoot ('platform-postgres-' + $platformRunToken)))
if (-not $platformRuntimeRoot.StartsWith($platformAllowedRoot + [System.IO.Path]::DirectorySeparatorChar)) { throw 'Invalid disposable runtime directory.' }
$platformUsedPorts = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port
do { $platformPort = Get-Random -Minimum 54000 -Maximum 59001 } while ($platformPort -in $platformUsedPorts)
$platformDockerArgs = @('run', '--detach', '--rm', '--pull=never', '--name', $platformContainer,
    '--label', 'codex.platform.disposable=true', '--publish', ('127.0.0.1:' + $platformPort + ':5432'),
    '--user', 'postgres', '--cap-drop=ALL', '--security-opt=no-new-privileges', '--memory=1g', '--cpus=2',
    '--mount', 'type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-mode=1777,tmpfs-size=536870912',
    '--env', 'PGDATA=/var/lib/postgresql/data/pgdata', '--env', ('POSTGRES_DB=' + $platformDatabase),
    '--env', 'POSTGRES_USER=platform_test', '--env', ('POSTGRES_PASSWORD=' + $platformPassword), 'postgres:16-alpine')
$platformContainerId = & docker @platformDockerArgs
if ($LASTEXITCODE -ne 0) { throw 'The isolated PostgreSQL container could not start.' }
New-Item -ItemType Directory -Path $platformRuntimeRoot | Out-Null
$platformManifest = @{ purpose='isolated-platform-tests'; container=$platformContainer; database=$platformDatabase; port=$platformPort; user='platform_test'; password=$platformPassword }
$platformManifestPath = Join-Path $platformRuntimeRoot 'connection.json'
[System.IO.File]::WriteAllText($platformManifestPath, ($platformManifest | ConvertTo-Json), [System.Text.UTF8Encoding]::new($false))
$platformReady = $false
for ($platformAttempt = 0; $platformAttempt -lt 60; $platformAttempt++) {
    & docker exec $platformContainer pg_isready -U platform_test -d $platformDatabase *> $null
    if ($LASTEXITCODE -eq 0) { $platformReady = $true; break }
    Start-Sleep -Milliseconds 500
}
if (-not $platformReady) { throw ('The disposable PostgreSQL container is not ready. Inspect ' + $platformContainer) }
Write-Output ('Disposable container ready: ' + $platformContainer)
Write-Output ('Guarded manifest: ' + $platformManifestPath)
