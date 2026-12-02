# ADR-0004 prototip: langgraph worker'ının izole OCI imajını üretir.
# Kullanım: powershell -File scripts/build_worker_image.ps1
# Sonrasında izole koşum testi: pytest tests/oci/test_worker_image.py
docker build -f docker/worker-langgraph.Dockerfile -t arena-worker-langgraph:local .
if ($LASTEXITCODE -ne 0) {
    Write-Error "Worker imaji uretilemedi."
    exit 1
}
docker image inspect arena-worker-langgraph:local --format "imaj hazir: {{.RepoTags}} ({{.Size}} bytes)"
