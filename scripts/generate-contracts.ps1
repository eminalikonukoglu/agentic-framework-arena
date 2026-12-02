# Contracts: validate JSON Schemas and (re)generate Python/TypeScript types.
# C1 kapanışı: üretim ARTIK GERÇEK — scripts/generate_contracts.py şemalardan
# generated.ts + generated.py üretir (deterministik çıktı, drift testi var).
Write-Host "Validating and generating contracts..." -ForegroundColor Cyan

python (Join-Path $PSScriptRoot "generate_contracts.py")
if ($LASTEXITCODE -ne 0) {
    Write-Error "Contract generation failed."
    exit 1
}

python (Join-Path $PSScriptRoot "generate_contracts.py") --check
if ($LASTEXITCODE -ne 0) {
    Write-Error "Contract drift detected."
    exit 1
}

Write-Host "Contracts generated and verified!" -ForegroundColor Green
