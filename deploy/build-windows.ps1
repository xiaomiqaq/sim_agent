$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
  $node = Get-Command node.exe -ErrorAction Stop
  $npm = Get-Command npm.cmd -ErrorAction Stop
  Write-Host "Node: $($node.Source)"
  uv sync --project deep_agent --locked
  if ($LASTEXITCODE -ne 0) { throw "Python dependency installation failed" }
  & $npm.Source run check
  if ($LASTEXITCODE -ne 0) { throw "npm run check failed with exit code $LASTEXITCODE" }
  $webLogPath = Join-Path $Root ".run\windows-web-build.log"
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $webLogPath) | Out-Null
  $previousErrorActionPreference = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  & $npm.Source run build --workspace web -- --webpack *> $webLogPath
  $ErrorActionPreference = $previousErrorActionPreference
  $webLog = Get-Content -LiteralPath $webLogPath -Raw
  Write-Output $webLog
  $webExitCode = $LASTEXITCODE
  if ($webExitCode -ne 0) {
    if (-not ($webLog -match "SecurityFatalError")) {
      throw "Next.js frontend build failed with exit code $webExitCode"
    }
    Write-Warning "Next.js reported a security advisory. Retrying the build once."
    & $npm.Source run build --workspace web -- --webpack
    if ($LASTEXITCODE -ne 0) { throw "Next.js frontend retry failed with exit code $LASTEXITCODE" }
  }
  Write-Host "Windows build completed."
}
finally {
  Pop-Location
}
