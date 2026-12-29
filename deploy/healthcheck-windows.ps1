$ErrorActionPreference = "Stop"
foreach ($target in @(
  @{ Name = "Python backend"; Url = "http://127.0.0.1:3003/healthz" },
  @{ Name = "Next.js frontend"; Url = "http://127.0.0.1:3011/" }
)) {
  try {
    $response = Invoke-WebRequest -Uri $target.Url -UseBasicParsing -TimeoutSec 10
    if ($response.StatusCode -lt 200 -or $response.StatusCode -ge 400) { throw "HTTP $($response.StatusCode)" }
    Write-Host "$($target.Name): OK"
  }
  catch {
    Write-Error "$($target.Name): FAILED ($($_.Exception.Message))"
  }
}
