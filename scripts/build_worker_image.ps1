# ADR-0004 prototip: izole worker imajlarını üretir (langgraph + google-adk).
# Kullanım: powershell -File scripts/build_worker_image.ps1
# Sonrasında izole koşum testi: pytest tests/oci
$images = @(
    @{ Dockerfile = "docker/worker-langgraph.Dockerfile"; Tag = "arena-worker-langgraph:local" },
    @{ Dockerfile = "docker/worker-adk.Dockerfile";       Tag = "arena-worker-adk:local" }
)
$failed = $false
foreach ($image in $images) {
    Write-Host "== build: $($image.Tag) =="
    docker build -f $image.Dockerfile -t $image.Tag .
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Imaj uretilemedi: $($image.Tag)"
        $failed = $true
        continue
    }
    docker image inspect $image.Tag --format "imaj hazir: {{.RepoTags}} ({{.Size}} bytes)"
}
if ($failed) { exit 1 }
