# ADR-0004 prototip: izole worker imajlarını üretir (10 framework: 9 Python
# + mastra Node.js). NOT: mastra imajı benchmarks/bridges/mastra altındaki
# package.json + package-lock.json ister (npm ci kilitli kurulum yapar;
# lock yoksa build bilinçli olarak başarısız olur — npm install fallback yok).
# Kullanım: powershell -File scripts/build_worker_image.ps1
# Sonrasında izole koşum testi: pytest tests/oci
$images = @(
    @{ Dockerfile = "docker/worker-langgraph.Dockerfile";     Tag = "arena-worker-langgraph:local" },
    @{ Dockerfile = "docker/worker-adk.Dockerfile";           Tag = "arena-worker-adk:local" },
    @{ Dockerfile = "docker/worker-crewai.Dockerfile";        Tag = "arena-worker-crewai:local" },
    @{ Dockerfile = "docker/worker-agno.Dockerfile";          Tag = "arena-worker-agno:local" },
    @{ Dockerfile = "docker/worker-llama-agents.Dockerfile";  Tag = "arena-worker-llama-agents:local" },
    @{ Dockerfile = "docker/worker-microsoft-af.Dockerfile";  Tag = "arena-worker-microsoft-af:local" },
    @{ Dockerfile = "docker/worker-openai-agents.Dockerfile"; Tag = "arena-worker-openai-agents:local" },
    @{ Dockerfile = "docker/worker-pydantic-ai.Dockerfile";   Tag = "arena-worker-pydantic-ai:local" },
    @{ Dockerfile = "docker/worker-smolagents.Dockerfile";    Tag = "arena-worker-smolagents:local" },
    @{ Dockerfile = "docker/worker-mastra.Dockerfile";        Tag = "arena-worker-mastra:local" }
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
