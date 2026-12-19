# Usage: $env:GRAFANA_URL="http://localhost:3000"; .\run.ps1   (needs python and node/npm)
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force out | Out-Null
Remove-Item -ErrorAction SilentlyContinue out\api_results.json, out\visual_results.json
$py = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "py" }
if (-not (Test-Path node_modules)) { npm install --no-audit --no-fund }
& $py api_test.py; $a = $LASTEXITCODE
npx playwright test; $v = $LASTEXITCODE
& $py report.py; $r = $LASTEXITCODE
if ($a -ne 0 -or $v -ne 0 -or $r -ne 0) { exit 1 }
