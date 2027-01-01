param([switch]$AllHealthcare, [switch]$FrontDeskOnly, [switch]$FlowOnly, [switch]$CashlessOnly, [switch]$DischargeOnly)
$ErrorActionPreference = 'Stop'
$hospitalRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../..'))
$hospitalRuntime = Join-Path $hospitalRepo '.dev-runtime'
$hospitalRun = Join-Path $hospitalRuntime ('hospital-browser-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $hospitalRun -Force | Out-Null
$hospitalFrontend = Join-Path $hospitalRepo 'Frontend'
$hospitalEnvironmentKeys = @('INSURANCE_BROWSER_DB', 'INSURANCE_BROWSER_SEED', 'HEALTHCARE_INSURANCE_E2E', 'DJANGO_TEST_SQLITE', 'DJANGO_ENV', 'POSTGRES_PASSWORD', 'NEXT_DIST_DIR', 'NEXT_TELEMETRY_DISABLED')
$hospitalPreviousEnvironment = @{}
foreach ($hospitalEnvironmentKey in $hospitalEnvironmentKeys) { $hospitalPreviousEnvironment[$hospitalEnvironmentKey] = [Environment]::GetEnvironmentVariable($hospitalEnvironmentKey, 'Process') }
$env:INSURANCE_BROWSER_DB = Join-Path $hospitalRun 'hospital.sqlite3'
$env:INSURANCE_BROWSER_SEED = Join-Path $hospitalRun 'seed.json'
$env:HEALTHCARE_INSURANCE_E2E = $env:INSURANCE_BROWSER_SEED
$env:DJANGO_TEST_SQLITE = '1'
$env:DJANGO_ENV = 'development'
$env:POSTGRES_PASSWORD = 'local-healthcare-test-only'
$env:NEXT_DIST_DIR = '.next-hospital-e2e'
$env:NEXT_TELEMETRY_DISABLED = '1'
Copy-Item -LiteralPath (Join-Path $hospitalFrontend 'tsconfig.json') -Destination (Join-Path $hospitalRun 'tsconfig.before.json')
Copy-Item -LiteralPath (Join-Path $hospitalFrontend 'next-env.d.ts') -Destination (Join-Path $hospitalRun 'next-env.before.d.ts')
$hospitalBinary = Join-Path $hospitalRepo 'backend/.venv/Scripts/python.exe'
$hospitalFixture = Join-Path $PSScriptRoot 'browser_fixture.py'
$hospitalServer = $null
Push-Location $hospitalFrontend
try {
  $hospitalServer = Start-Process -FilePath $hospitalBinary -ArgumentList ('"{0}"' -f $hospitalFixture) -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $hospitalRun 'server.stdout') -RedirectStandardError (Join-Path $hospitalRun 'server.stderr')
  $hospitalReady = $false
  for ($hospitalAttempt = 0; $hospitalAttempt -lt 60; $hospitalAttempt++) {
    if ($hospitalServer.HasExited) { Get-Content -LiteralPath (Join-Path $hospitalRun 'server.stderr') -Tail 20; throw 'Disposable hospital fixture failed.' }
    if (Test-Path -LiteralPath $env:INSURANCE_BROWSER_SEED) {
      try { if ((Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8429/api/v1/health' -TimeoutSec 2).StatusCode -eq 200) { $hospitalReady = $true; break } } catch {}
    }
    Start-Sleep -Seconds 1
  }
  if (!$hospitalReady) { throw 'Disposable hospital fixture did not become ready.' }
  $hospitalSpecs = if ($AllHealthcare) { 'healthcare.*\.spec\.ts' } elseif ($DischargeOnly) { 'healthcare-discharge.spec.ts' } elseif ($CashlessOnly) { 'healthcare-cashless.spec.ts' } elseif ($FlowOnly) { 'healthcare-flow.spec.ts' } elseif ($FrontDeskOnly) { 'healthcare-frontdesk.spec.ts' } else { 'healthcare-hospital.spec.ts' }
  & ./node_modules/.bin/playwright.cmd test --config playwright.hospital.config.ts $hospitalSpecs --project=chromium --workers=1 --reporter=line
  $hospitalResult = $LASTEXITCODE
  if ($hospitalResult -ne 0) { throw ('Hospital browser validation failed: ' + $hospitalResult) }
} finally {
  if ($hospitalServer -and !$hospitalServer.HasExited) { Stop-Process -Id $hospitalServer.Id; Wait-Process -Id $hospitalServer.Id -ErrorAction SilentlyContinue }
  Copy-Item -LiteralPath (Join-Path $hospitalRun 'tsconfig.before.json') -Destination (Join-Path $hospitalFrontend 'tsconfig.json')
  Copy-Item -LiteralPath (Join-Path $hospitalRun 'next-env.before.d.ts') -Destination (Join-Path $hospitalFrontend 'next-env.d.ts')
  foreach ($hospitalArtifact in @($env:INSURANCE_BROWSER_DB, $env:INSURANCE_BROWSER_SEED, ($env:INSURANCE_BROWSER_DB + '.private'), ($env:INSURANCE_BROWSER_DB + '.clinical'), ($env:INSURANCE_BROWSER_DB + '.claims'), ($env:INSURANCE_BROWSER_DB + '.media'))) {
    $hospitalResolved = [IO.Path]::GetFullPath($hospitalArtifact)
    if (!$hospitalResolved.StartsWith(([IO.Path]::GetFullPath($hospitalRun) + [IO.Path]::DirectorySeparatorChar), [StringComparison]::OrdinalIgnoreCase)) { throw 'Refusing cleanup outside the disposable fixture directory.' }
    if (Test-Path -LiteralPath $hospitalResolved) { Remove-Item -LiteralPath $hospitalResolved -Recurse -Force }
  }
  Pop-Location
  foreach ($hospitalEnvironmentKey in $hospitalEnvironmentKeys) { [Environment]::SetEnvironmentVariable($hospitalEnvironmentKey, $hospitalPreviousEnvironment[$hospitalEnvironmentKey], 'Process') }
}
