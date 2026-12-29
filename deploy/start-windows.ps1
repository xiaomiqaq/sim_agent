$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $Root ".run"
$Python = Join-Path $Root "deep_agent\.venv\Scripts\python.exe"
$WebDir = Join-Path $Root "web"
$Node = (Get-Command node.exe -ErrorAction Stop).Source

if (-not (Test-Path -LiteralPath $Python)) {
  throw "Python environment missing. Run uv sync --project deep_agent --locked first."
}
if (-not (Test-Path -LiteralPath (Join-Path $WebDir ".next\BUILD_ID"))) {
  throw "Frontend build output is missing. Run deploy\build-windows.ps1 first."
}

New-Item -ItemType Directory -Force -Path $RunDir | Out-Null
$env:NEXT_TELEMETRY_DISABLED = "1"
$env:COPILOTKIT_TELEMETRY_DISABLED = "1"

$envFile = Join-Path $Root "deep_agent\.env"
if (-not (Test-Path -LiteralPath $envFile) -and -not (Test-Path -LiteralPath (Join-Path $Root "server\.env"))) {
  Copy-Item -LiteralPath (Join-Path $Root "deep_agent\.env.example") -Destination $envFile
  Write-Host "Created $envFile. Fill in model and AFSIM settings as needed."
}

function Start-ServiceProcess([string]$Name, [string]$Executable, [string]$WorkingDirectory, [string[]]$Arguments) {
  $stdout = Join-Path $RunDir "$Name.stdout.log"
  $stderr = Join-Path $RunDir "$Name.stderr.log"
  $existingPidFile = Join-Path $RunDir "$Name.pid"
  if (Test-Path -LiteralPath $existingPidFile) {
    $existingPid = Get-Content -LiteralPath $existingPidFile -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($existingPid -and (Get-Process -Id ([int]$existingPid) -ErrorAction SilentlyContinue)) {
      throw "$Name is already running with PID $existingPid. Run deploy\stop-windows.ps1 first."
    }
    Remove-Item -LiteralPath $existingPidFile -Force -ErrorAction SilentlyContinue
  }
  $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -WorkingDirectory $WorkingDirectory -RedirectStandardOutput $stdout -RedirectStandardError $stderr -WindowStyle Hidden -PassThru
  Set-Content -LiteralPath (Join-Path $RunDir "$Name.pid") -Value $process.Id -NoNewline
  return $process
}

$backend = Start-ServiceProcess "backend" $Python $Root @("-m", "deep_agent")
$frontend = Start-ServiceProcess "frontend" $Node $WebDir @((Join-Path $Root "node_modules\next\dist\bin\next"), "start", "--hostname", "127.0.0.1", "-p", "3011")
Write-Host "AFSIM Agent started."
Write-Host "Frontend: http://127.0.0.1:3011/"
Write-Host "Backend: http://127.0.0.1:3003/healthz"
Write-Host "Logs: $RunDir"
