$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $Root ".run"
foreach ($name in @("frontend", "backend")) {
  $pidFile = Join-Path $RunDir "$name.pid"
  if (-not (Test-Path -LiteralPath $pidFile)) { continue }
  $pidText = Get-Content -LiteralPath $pidFile | Select-Object -First 1
  if ($pidText -match '^\d+$') {
    $process = Get-Process -Id ([int]$pidText) -ErrorAction SilentlyContinue
    if ($process) {
      Stop-Process -Id $process.Id -Force
      Write-Host "Stopped $name, PID $($process.Id)"
    }
  }
  Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
}
