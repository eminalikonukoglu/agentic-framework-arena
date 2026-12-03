"""Halka C [5-01/5-02/5-03]: manifest sürüm/şema dürüstlüğü regreseyonu.

- Tüm runtimes/*/manifest.yaml dosyaları runner.validate_manifest'tan SIFIR hata almalı
  (artık capabilities/simulation/implementation/status enum'larını da zorluyor).
- Var olmayan sürüm pin'leri (0.1.0 @ microsoft-af/llama-agents) geri dönmemeli.
- mockData sürümleri manifest'lerle birebir eşleşmeli ([5-06]).
"""

import json
from pathlib import Path

import yaml

from arena_api import runner

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIMES_DIR = REPO_ROOT / "runtimes"

# PyPI'da kanıtlanmış gerçek sürümler — ama DÜRÜST kural: manifest, GERÇEKTEN
# koşulan sürümü beyan eder (pilot uv.lock + OCI imajlarında pinli olan).
# langgraph 1.2.24/google-adk 2.15.1 PyPI'ın güncel sürümüydü; ortam henüz
# 1.0.5/1.20.0 koşuyor — yükseltme ayrı iştir, beyan ölçülene denk olmalı.
EXPECTED_PINS = {
    "langgraph": "1.0.5",
    "google-adk": "1.20.0",
    "openai-agents": "0.26.1",
    "crewai": "1.15.47",
    "agno": "3.2.1",
    "pydantic-ai": "2.77.0",
    "smolagents": "1.26.0",
    "mastra": "1.86.0",
    "microsoft-af": "1.26.0",
    "llama-agents": "2.26.1",
}


def test_all_manifests_pass_contract_validation():
    """[5-03] 10/10 manifest sözleşme doğrulayıcıdan temiz geçmeli."""
    checked = 0
    for path in sorted(RUNTIMES_DIR.glob("*/manifest.yaml")):
        manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
        errors = runner.validate_manifest(manifest, manifest["id"])
        assert errors == [], f"{path.name}: {errors}"
        checked += 1
    assert checked == 10, f"beklenen 10 manifest, bulunan {checked}"


def test_nonexistent_version_pins_are_gone():
    """[5-01] PyPI'da hiç var olmamış 0.1.0 pin'leri bir daha görünmemeli."""
    for framework_id, version in EXPECTED_PINS.items():
        manifest = yaml.safe_load((RUNTIMES_DIR / framework_id / "manifest.yaml").read_text(encoding="utf-8"))
        assert manifest["release_version"] == version, framework_id
        assert manifest["docs_revision"] == f"v{version}", framework_id


def test_llama_agents_package_rename_recorded():
    """[5-01] llama-agents: ölü PyPI paketi yerine gerçek çekirdek llama-index-workflows."""
    manifest = yaml.safe_load((RUNTIMES_DIR / "llama-agents" / "manifest.yaml").read_text(encoding="utf-8"))
    assert manifest["package"] == "llama-index-workflows"


def test_mockdata_versions_match_manifests():
    """[5-06] UI mock sürümleri manifest release_version ile birebir aynı olmalı."""
    mock_path = REPO_ROOT / "apps" / "web" / "src" / "data" / "mockData.ts"
    text = mock_path.read_text(encoding="utf-8")
    name_to_manifest = {
        "LangGraph": "langgraph",
        "Google ADK": "google-adk",
        "OpenAI Agents": "openai-agents",
        "CrewAI": "crewai",
        "Pydantic AI": "pydantic-ai",
        "Agno": "agno",
        "LlamaAgents": "llama-agents",
        "Smolagents": "smolagents",
        "Mastra": "mastra",
        "Microsoft AF": "microsoft-af",
    }
    for display, framework_id in name_to_manifest.items():
        manifest = yaml.safe_load((RUNTIMES_DIR / framework_id / "manifest.yaml").read_text(encoding="utf-8"))
        expected = f'version: "{manifest["release_version"]}"'
        # Aynı satırda o framework'ün adı geçmeli (satır bazlı eşleşme).
        rows = [line for line in text.splitlines() if f'name: "{display}"' in line]
        assert rows, f"mockData'da {display} satırı yok"
        assert any(expected in row for row in rows), f"{display}: mock sürüm ≠ manifest {manifest['release_version']}"


def test_schema_file_declares_rev3_fields():
    """[5-03] JSON şeması artık declared + simulation/implementation alanlarını tanıyor."""
    schema = json.loads((REPO_ROOT / "packages" / "contracts" / "schemas" / "framework-manifest.json").read_text(encoding="utf-8"))
    capability_enum = schema["properties"]["capabilities"]["additionalProperties"]["enum"]
    assert "declared" in capability_enum
    assert schema["properties"]["simulation"]["enum"] == ["reference-worker", "sdk-integration"]
    assert schema["properties"]["implementation"]["enum"] == ["embedded-sim", "native-worker"]


def test_validate_manifest_rejects_unknown_enums():
    """Doğrulayıcı tanımsız enum değerlerini yakalamalı (CI'nın kör kalmaması için)."""
    base = {
        "id": "x",
        "upstream": "u",
        "runtime": "python",
        "package": "p",
        "release_version": "1.0.0",
        "worker_protocol": 1,
        "capabilities": {"tool_calling": "declared"},
        "status": "ready_cold",
    }
    assert runner.validate_manifest(base, "x") == []
    bad_caps = {**base, "capabilities": {"tool_calling": "magical"}}
    assert any("capability tool_calling" in e for e in runner.validate_manifest(bad_caps, "x"))
    bad_sim = {**base, "simulation": "full-sdk"}
    assert any("simulation" in e for e in runner.validate_manifest(bad_sim, "x"))
    bad_impl = {**base, "implementation": "wasm"}
    assert any("implementation" in e for e in runner.validate_manifest(bad_impl, "x"))
    bad_status = {**base, "status": "kinda-fine"}
    assert any("status" in e for e in runner.validate_manifest(bad_status, "x"))
